#!/usr/bin/python3.12 -ISB
"""Root-owned bounded probe for the unprivileged affiliate monitor."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import tempfile
from pathlib import Path

evaluate = runpy.run_path(
    "/usr/local/lib/affiliate-monitor/affiliate_monitor_contract.py"
)["evaluate"]

PROJECT = "affiliate-home"
STATE = Path("/run/affiliate-monitor-worker/worker.status")


def run(*args: str) -> tuple[int, str]:
    result = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=8,
        env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
    )
    return result.returncode, result.stdout.strip()


def ids(service: str, running: bool = False) -> list[str]:
    args = [
        "/usr/bin/docker",
        "ps",
        "-q" if running else "-aq",
        "--no-trunc",
        "--filter",
        f"label=com.docker.compose.project={PROJECT}",
        "--filter",
        f"label=com.docker.compose.service={service}",
    ]
    code, output = run(*args)
    if code:
        raise RuntimeError("Docker container inspection failed")
    return [line for line in output.splitlines() if line]


def inspect(container: str, template: str) -> str:
    code, output = run("/usr/bin/docker", "inspect", "-f", template, container)
    if code:
        raise RuntimeError("Docker container inspection failed")
    return output


def probe() -> dict[str, str]:
    STATE.unlink(missing_ok=True)
    api = ids("api")
    redis = ids("redis")
    worker = ids("celery-worker")
    beat = ids("celery-beat")
    if not all(len(items) == 1 for items in (api, redis, worker, beat)):
        raise RuntimeError("approved container cardinality is not satisfied")

    api_env = inspect(api[0], "{{range .Config.Env}}{{println .}}{{end}}")
    env = dict(line.split("=", 1) for line in api_env.splitlines() if "=" in line)
    redis_db = env.get("REDIS_DB") or "0"
    latch_key = env.get(
        "AUTOMATION_REDIS_EXECUTION_LATCH_KEY", "product-a:automation:execution-enabled"
    )
    latch_code, latch = run(
        "/usr/bin/docker", "exec", redis[0], "redis-cli", "--raw", "-n", redis_db,
        "EXISTS", latch_key,
    )
    if latch_code:
        latch = "error"

    worker_status = inspect(worker[0], "{{.State.Status}}")
    beat_status = inspect(beat[0], "{{.State.Status}}")
    worker_ping_code, worker_ping = run(
        "/usr/bin/docker", "exec", worker[0], "celery", "-A", "app.worker.celery_app",
        "inspect", "ping", "--timeout=2",
    )
    worker_ping_value = "pass" if worker_ping_code == 0 and "pong" in worker_ping else "fail"

    if beat_status == "running":
        scheduler_code, scheduler = run(
            "/usr/bin/docker", "exec", beat[0], "sh", "-ceu",
            "test \"$(pgrep -fc 'celery.*beat')\" = 1",
        )
        schedulers = "1" if scheduler_code == 0 else "invalid"
    else:
        schedulers = "0"

    infra = "pass"
    for endpoint in ("http://127.0.0.1:8000/health", "http://127.0.0.1:8000/ready"):
        code, _ = run("/usr/bin/curl", "--max-time", "4", "-fsS", endpoint)
        if code:
            infra = "fail"
    frontend_code, _ = run(
        "/usr/bin/curl", "--max-time", "4", "-fsS", "http://127.0.0.1:3000/"
    )
    frontend = "pass" if frontend_code == 0 else "fail"

    snapshot = {
        "execution": env.get("AUTOMATION_EXECUTION_ENABLED"),
        "workspace": env.get("AUTOMATION_WORKSPACE_ACTIVATION_ENABLED"),
        "emergency": env.get("AUTOMATION_EMERGENCY_STOP"),
        "latch": latch if latch_code == 0 else "error",
        "worker": worker_status,
        "worker_ping": worker_ping_value,
        "beat": beat_status,
        "schedulers": schedulers,
        "heartbeat": "unknown",
        "infrastructure": infra,
        "frontend": frontend,
    }
    mode, failures = evaluate(snapshot)
    state = {"mode": mode or "invalid", "worker_ping": worker_ping_value, **snapshot}
    if failures:
        state["failure"] = ";".join(failures)
    STATE.parent.mkdir(mode=0o755, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".affiliate-monitor-worker.", dir=STATE.parent, text=True
    )
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, STATE)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    if failures:
        raise SystemExit(";".join(failures))
    return state


if __name__ == "__main__":
    if os.geteuid() != 0:
        raise SystemExit(2)
    probe()
