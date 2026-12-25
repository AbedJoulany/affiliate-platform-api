#!/usr/bin/env python3
"""Temporary, fixed-argv maintenance broker.

The protocol is framed JSON over a peer-checked Unix socket.  It exposes
diagnostics, artifact verification, status, and one fixed deployment job.  No
request can supply a path, shell, Docker argument, systemd argument, or
executable.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import re
import signal
import socket
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_LIFETIME = 3600
MAX_REQUEST = 16384
MAX_RESPONSE = 16384
DEPLOY_BUDGET = 55 * 60
SOCKET = "/run/affiliate-maintenance/broker.sock"
SOCKET_DIR = "/run/affiliate-maintenance"
LOCK = "/run/affiliate-maintenance/operation.lock"
AUDIT = "/var/log/affiliate-maintenance-broker.log"
STATE = "/var/lib/affiliate-final-maintenance"
TOKEN = "/var/lib/affiliate-final-deployment/automation-owner-token"
SCRIPT = "/usr/local/sbin/affiliate-final-maintenance.sh"
SCRIPT_SHA = "2a9088505b33fc7501f21884100d82a006f36582371bbe7c266a527bf0ad9a5f"
RECURRING_SCRIPT = "/usr/local/sbin/affiliate-recurring-preparation.sh"
RECURRING_SCRIPT_SHA = "60ef26e55fd2b29180fe8ea6985cde04eefa5b3de298df4b61eb159e2fcdf7ea"
DEPLOY_ROOT = "/var/lib/affiliate-direct-deployment"
RELEASE_ROOT = "/var/lib/affiliate-releases"
CURRENT_RELEASE = "/var/lib/affiliate-direct-deployment/release"
CLOSED_OVERRIDE = "/var/lib/affiliate-direct-deployment/closed.override.yml"
REVIEW = "/home/abedallahj/affiliate-readiness"
PROJECT = "affiliate-home"
WORKSPACE = "Affiliate Platform ubunto"
DOCKER = "/usr/bin/docker"
MONITORS = {
    "check.py": "bed404da7ae6990364c90e34678f5e2ec2666c099e621103fe96115e3c2c1280",
    "affiliate-monitor.service": "268c6bbed2e5849067c2a7dd4f04d1e7eec7defac8ad887ce63f59aa267c228e",
    "affiliate-monitor.timer": "0a5f61409ad532676038f16a0b600faa7ee02940190858eed1d9d0fd584c37cf",
}
DEPS = (
    "/bin/bash",
    "/usr/bin/awk",
    "/usr/bin/basename",
    "/usr/bin/cat",
    "/usr/bin/chmod",
    "/usr/bin/chown",
    "/usr/bin/curl",
    "/usr/bin/date",
    "/usr/bin/dirname",
    "/usr/bin/docker",
    "/usr/bin/find",
    "/usr/bin/flock",
    "/usr/bin/getfacl",
    "/usr/bin/grep",
    "/usr/bin/hostname",
    "/usr/bin/id",
    "/usr/bin/install",
    "/usr/bin/journalctl",
    "/usr/bin/mkdir",
    "/usr/bin/mv",
    "/usr/bin/python3",
    "/usr/bin/sed",
    "/usr/bin/sha256sum",
    "/usr/bin/sleep",
    "/usr/bin/sort",
    "/usr/bin/stat",
    "/usr/bin/systemctl",
    "/usr/bin/systemd-analyze",
    "/usr/bin/tar",
    "/usr/bin/tee",
    "/usr/bin/timeout",
    "/usr/bin/tr",
    "/usr/bin/wc",
    "/usr/bin/xargs",
    "/usr/bin/git",
)
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/nonexistent", "LC_ALL": "C"}
ERRORS = {
    "accepted": "operation accepted",
    "running": "operation is running",
    "completed": "operation completed",
    "E_DUPLICATE": "another deployment is active",
    "E_EXPIRED": "insufficient broker lifetime remains",
    "E_AUTH": "application authorization did not match the approved workspace",
    "E_PREFLIGHT": "preflight blocker detected",
    "E_EXEC": "approved maintenance failed; inspect protected evidence",
    "E_INTERRUPTED": "operation interrupted; fixed recovery handling was invoked",
    "E_PROTOCOL": "request rejected by broker protocol",
}
STATES = {"queued", "running", "completed", "failed", "interrupted", "rejected"}
FAILURE_PHASES = {
    10: "preflight",
    20: "backup_restore",
    30: "build",
    40: "deploy",
    50: "monitor",
    60: "acceptance",
}
FAILURE_CODES = {
    10: "E_PREFLIGHT",
    20: "E_BACKUP",
    30: "E_BUILD",
    40: "E_DEPLOY",
    50: "E_MONITOR",
    60: "E_ACCEPTANCE",
}


class BrokerError(Exception):
    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(detail or ERRORS.get(code, "operation failed"))


def _hash_file(path: str, root: bool = False) -> str:
    s = os.lstat(path)
    if not stat.S_ISREG(s.st_mode) or (root and (s.st_uid != 0 or s.st_mode & 0o022)):
        raise BrokerError("E_PREFLIGHT", "unsafe protected file")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def _release_state() -> tuple[str, str, str] | None:
    """Return the protected release, staged source, and expected schema."""
    try:
        candidate = Path(CURRENT_RELEASE).read_text(encoding="ascii").strip()
        expected = Path(f"{DEPLOY_ROOT}/expected-revision").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    if not re.fullmatch(r"[0-9a-f]{40}", candidate) or not re.fullmatch(r"[0-9]+", expected):
        return None
    return (
        f"{RELEASE_ROOT}/{candidate}",
        f"{DEPLOY_ROOT}/source-{candidate}",
        expected,
    )


def _path_check(path: str, root_file: bool = False) -> dict[str, Any]:
    issue = None
    try:
        s = os.lstat(path)
        if root_file and (s.st_uid != 0 or s.st_mode & 0o022):
            issue = "owner_or_mode"
        if stat.S_ISLNK(s.st_mode):
            issue = "symlink"
        p = os.path.dirname(path)
        while issue is None and p and p != "/":
            q = os.lstat(p)
            if stat.S_ISLNK(q.st_mode) or q.st_uid != 0 or q.st_mode & 0o022:
                issue = "unsafe_parent"
                break
            p = os.path.dirname(p)
    except OSError:
        issue = "missing_or_unreadable"
    return {"path": path, "ok": issue is None, "issue": issue}


def _run(
    argv: list[str], timeout: int = 30, stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        argv,
        input=stdin,
        capture_output=True,
        env=ENV,
        timeout=timeout,
        check=False,
    )


def _docker(*args: str, timeout: int = 30) -> subprocess.CompletedProcess[bytes]:
    return _run([DOCKER, "--host=unix:///run/docker.sock", *args], timeout)


def _lines(result: subprocess.CompletedProcess[bytes]) -> list[str]:
    return result.stdout.decode("utf-8", "replace").splitlines()


def _deps() -> list[dict[str, Any]]:
    def secure_resolution(path: str) -> str:
        absolute = os.path.abspath(path)
        current = "/"
        for part in absolute.split("/")[1:]:
            candidate = os.path.join(current, part)
            item = os.lstat(candidate)
            if item.st_uid != 0 or (not stat.S_ISLNK(item.st_mode) and item.st_mode & 0o022):
                raise OSError("unsafe dependency component")
            current = os.path.realpath(candidate) if stat.S_ISLNK(item.st_mode) else candidate
        resolved = os.path.realpath(path)
        final = os.lstat(resolved)
        if not stat.S_ISREG(final.st_mode) or final.st_uid != 0 or final.st_mode & 0o022:
            raise OSError("unsafe dependency target")
        return resolved

    out = []
    for path in DEPS:
        try:
            out.append({"path": path, "ok": True, "resolved": secure_resolution(path)})
        except OSError:
            out.append({"path": path, "ok": False, "resolved": None})
    return out


def verify_artifacts() -> dict[str, Any]:
    issues = []
    for name, expected in MONITORS.items():
        try:
            if _hash_file(f"{REVIEW}/{name}") != expected:
                issues.append(f"hash:{name}")
        except (OSError, BrokerError):
            issues.append(f"missing:{name}")
    for label, path, expected in (
        ("maintenance_script", SCRIPT, SCRIPT_SHA),
        ("recurring_script", RECURRING_SCRIPT, RECURRING_SCRIPT_SHA),
    ):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                s = os.fstat(fd)
                h = hashlib.sha256()
                while chunk := os.read(fd, 1024 * 1024):
                    h.update(chunk)
                if s.st_uid != 0 or s.st_mode & 0o022 or h.hexdigest() != expected:
                    issues.append(label)
            finally:
                os.close(fd)
        except OSError:
            issues.append(f"{label}_open")
    release_state = _release_state()
    if release_state is None:
        issues.append("release_state")
    else:
        release, deploy, _ = release_state
        for label, path in (
            ("release", release),
            ("deploy_env", f"{deploy}/.env"),
            ("compose_supervised", f"{deploy}/docker-compose.supervised.yml"),
            ("compose_automation", f"{deploy}/docker-compose.automation.yml"),
            ("closed_override", CLOSED_OVERRIDE),
        ):
            checked = _path_check(path, True)
            if not checked["ok"]:
                issues.append(label)
    if any(not item["ok"] for item in _deps()):
        issues.append("host_dependencies")
    return {"operation": "verify_artifacts", "ok": not issues, "issues": issues}


def authorize_token(token: str) -> None:
    """Verify the token against the exact approved workspace before staging it."""
    ids = [
        x
        for x in _lines(
            _docker(
                "ps",
                "-q",
                "--no-trunc",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
                "--filter",
                "label=com.docker.compose.service=db",
            )
        )
        if re.fullmatch(r"[0-9a-f]{12,64}", x)
    ]
    if len(ids) != 1:
        raise BrokerError("E_AUTH")
    query = f"select id::text from public.workspaces where name = '{WORKSPACE}'"
    result = _docker(
        "exec",
        ids[0],
        "sh",
        "-ceu",
        f'exec psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "{query}"',
        timeout=20,
    )
    workspace_ids = [x for x in _lines(result) if re.fullmatch(r"[0-9a-f-]{36}", x)]
    if result.returncode != 0 or len(workspace_ids) != 1:
        raise BrokerError("E_AUTH")
    header = f"Authorization: Bearer {token}\nX-Workspace-Id: {workspace_ids[0]}\n".encode()
    check = _run(
        [
            "/usr/bin/curl",
            "--noproxy",
            "*",
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "20",
            "--max-redirs",
            "0",
            "--proto",
            "=http",
            "-H",
            "@-",
            "http://127.0.0.1:8000/api/v1/automation/config",
        ],
        timeout=25,
        stdin=header,
    )
    try:
        payload = json.loads(check.stdout.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise BrokerError("E_AUTH") from None
    if (
        check.returncode != 0
        or payload.get("workspace_id") != workspace_ids[0]
        or payload.get("execution_available") is not False
    ):
        raise BrokerError("E_AUTH")


def diagnostics() -> dict[str, Any]:
    blockers = []
    release_state = _release_state()
    release = release_state[0] if release_state else f"{RELEASE_ROOT}/missing"
    deploy = release_state[1] if release_state else f"{DEPLOY_ROOT}/missing"
    paths = [
        _path_check(p, root)
        for p, root in (
            (SOCKET_DIR, False),
            (STATE, False),
            (TOKEN, True),
            (SCRIPT, True),
            (f"{REVIEW}/check.py", False),
            (f"{REVIEW}/affiliate-monitor.service", False),
            (f"{REVIEW}/affiliate-monitor.timer", False),
            (f"{release}/Dockerfile", True),
            (f"{deploy}/docker-compose.supervised.yml", True),
            (f"{deploy}/docker-compose.automation.yml", True),
        )
    ]
    protected_paths = {SOCKET_DIR, STATE, TOKEN, SCRIPT}
    blockers += [
        f"path:{x['path']}:{x['issue']}"
        for x in paths
        if x["path"] in protected_paths and not x["ok"] and x["issue"] != "missing_or_unreadable"
    ]
    deps = _deps()
    if any(not x["ok"] for x in deps):
        blockers.append("host_dependencies")
    services = {}
    for name in ("api", "frontend", "db", "redis", "celery-worker", "celery-beat"):
        result = _docker(
            "ps",
            "-q",
            "--no-trunc",
            "--filter",
            f"label=com.docker.compose.project={PROJECT}",
            "--filter",
            f"label=com.docker.compose.service={name}",
        )
        ids = [x for x in _lines(result) if re.fullmatch(r"[0-9a-f]{12,64}", x)]
        services[name] = {"count": len(ids), "ok": result.returncode == 0 and len(ids) == 1}
        if not services[name]["ok"]:
            blockers.append(f"container:{name}")
    compose_result = _docker(
        "compose",
        "--project-name",
        PROJECT,
        "--project-directory",
        "/home/abedallahj/projects/affiliate-platform-api",
        "-f",
        "/home/abedallahj/projects/affiliate-platform-api/docker-compose.supervised.yml",
        "-f",
        "/home/abedallahj/projects/affiliate-platform-api/docker-compose.automation.yml",
        "--profile",
        "automation",
        "config",
        "--services",
    )
    compose_services = _lines(compose_result)
    compose = {
        "ok": compose_result.returncode == 0
        and all(name in compose_services for name in ("api", "celery-worker", "celery-beat")),
        "services": compose_services[:32],
    }
    if not compose["ok"]:
        blockers.append("compose_config_or_dependencies")
    volumes = {name: {"ok": False, "mount_count": 0} for name in services}
    images = {"candidate": False, "candidate_required_after_build": True, "rollback": {}}
    for name in services:
        ids = _lines(
            _docker(
                "ps",
                "-q",
                "--no-trunc",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
                "--filter",
                f"label=com.docker.compose.service={name}",
            )
        )
        if len(ids) == 1:
            inspected = _docker(
                "inspect", "--format", "{{.Id}}|{{.Image}}|{{range .Mounts}}x{{end}}", ids[0]
            )
            fields = (
                _lines(inspected)[0].split("|", 2)
                if inspected.returncode == 0 and _lines(inspected)
                else []
            )
            volumes[name] = {
                "ok": len(fields) == 3,
                "mount_count": len(fields[2]) if len(fields) == 3 else 0,
            }
            if not volumes[name]["ok"]:
                blockers.append(f"identity:{name}")
    candidate_ok = False
    if release_state is not None:
        candidate = release_state[0].rsplit("/", 1)[-1]
        try:
            image_id = Path(f"{DEPLOY_ROOT}/image-id").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            image_id = ""
        if re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            image = _docker(
                "image",
                "inspect",
                "--format",
                "{{.Id}}",
                f"affiliate-platform-backend:{candidate}",
            )
            candidate_ok = image.returncode == 0 and _lines(image) == [image_id]
    images["candidate"] = candidate_ok
    if not candidate_ok:
        blockers.append("candidate_image")
    rollback_services = {"api": "api", "worker": "celery-worker", "beat": "celery-beat"}
    for role, service in rollback_services.items():
        ids = [
            x
            for x in _lines(
                _docker(
                    "ps",
                    "-q",
                    "--no-trunc",
                    "--filter",
                    f"label=com.docker.compose.project={PROJECT}",
                    "--filter",
                    f"label=com.docker.compose.service={service}",
                )
            )
            if re.fullmatch(r"[0-9a-f]{12,64}", x)
        ]
        image_id = ""
        if len(ids) == 1:
            inspected = _docker("inspect", "--format", "{{.Image}}", ids[0])
            image_id = (
                _lines(inspected)[0] if inspected.returncode == 0 and _lines(inspected) else ""
            )
        valid = (
            bool(re.fullmatch(r"sha256:[0-9a-f]{64}", image_id))
            and _docker("image", "inspect", image_id).returncode == 0
        )
        images["rollback"][role] = {
            "ok": valid,
            "source": "running_container",
            "image_id": image_id,
        }
        if not valid:
            blockers.append(f"rollback_image:{role}")
    monitor_check = _run(
        [
            "/usr/bin/systemd-analyze",
            "verify",
            "--man=no",
            f"{REVIEW}/affiliate-monitor.service",
            f"{REVIEW}/affiliate-monitor.timer",
        ],
        timeout=20,
    )
    monitor_prerequisites = {
        "artifact_hashes": verify_artifacts()["ok"],
        "unit_syntax": monitor_check.returncode == 0,
    }
    if not all(monitor_prerequisites.values()):
        blockers.append("monitor_prerequisites")
    revision = "unknown"
    db = [
        x
        for x in _lines(
            _docker(
                "ps",
                "-q",
                "--no-trunc",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
                "--filter",
                "label=com.docker.compose.service=db",
            )
        )
        if re.fullmatch(r"[0-9a-f]{12,64}", x)
    ]
    if len(db) == 1:
        r = _docker(
            "exec",
            db[0],
            "sh",
            "-ceu",
            (
                "exec psql -v ON_ERROR_STOP=1 -U \"$POSTGRES_USER\" "
                '-d "$POSTGRES_DB" -At -c '
                "'select version_num from public.alembic_version'"
            ),
            timeout=20,
        )
        if r.returncode == 0 and _lines(r):
            revision = _lines(r)[0]
    expected_revision = release_state[2] if release_state is not None else ""
    if not expected_revision or revision != expected_revision:
        blockers.append("database_revision")
    gates = {}
    for name in ("api", "celery-worker", "celery-beat"):
        ids = _lines(
            _docker(
                "ps",
                "-q",
                "--no-trunc",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
                "--filter",
                f"label=com.docker.compose.service={name}",
            )
        )
        values = {}
        if len(ids) == 1:
            for line in _lines(
                _docker("inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", ids[0])
            ):
                if "=" in line and line.split("=", 1)[0] in {
                    "AUTOMATION_EXECUTION_ENABLED",
                    "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED",
                    "AUTOMATION_EMERGENCY_STOP",
                    "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED",
                }:
                    values[line.split("=", 1)[0]] = line.split("=", 1)[1]
        gates[name] = values
        if (
            values.get("AUTOMATION_EXECUTION_ENABLED") != "false"
            or values.get("AUTOMATION_WORKSPACE_ACTIVATION_ENABLED") != "false"
            or values.get("AUTOMATION_EMERGENCY_STOP") != "true"
        ):
            blockers.append(f"gate:{name}")
    redis = "unknown"
    ids = [
        x
        for x in _lines(
            _docker(
                "ps",
                "-q",
                "--no-trunc",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
                "--filter",
                "label=com.docker.compose.service=redis",
            )
        )
        if re.fullmatch(r"[0-9a-f]{12,64}", x)
    ]
    if len(ids) == 1:
        redis = (
            "absent"
            if _docker(
                "exec",
                ids[0],
                "sh",
                "-ceu",
                (
                    'test "$(redis-cli --raw -n "${REDIS_DB:-0}" EXISTS '
                    'product-a:automation:execution-enabled)" = 0'
                ),
                timeout=15,
            ).returncode
            == 0
            else "present_or_unreadable"
        )
    if redis != "absent":
        blockers.append("redis_execution_latch")
    backup = _run(
        [
            "/usr/bin/systemctl",
            "show",
            "affiliate-backup.timer",
            "-p",
            "LoadState",
            "-p",
            "ActiveState",
            "-p",
            "Result",
            "--no-pager",
        ]
    )
    backup_ok = (
        backup.returncode == 0
        and b"LoadState=loaded" in backup.stdout
        and b"ActiveState=active" in backup.stdout
    )
    if not backup_ok:
        blockers.append("backup_timer")
    health = {}
    for endpoint in ("health", "ready", "worker/health"):
        check = _run(
            [
                "/usr/bin/curl",
                "--noproxy",
                "*",
                "--fail",
                "--silent",
                "--show-error",
                "--max-time",
                "10",
                f"http://127.0.0.1:8000/{endpoint}",
            ],
            timeout=15,
        )
        health[endpoint] = check.returncode == 0
        if not health[endpoint]:
            blockers.append(f"runtime:{endpoint}")
    return {
        "operation": "diagnostics",
        "ok": not blockers,
        "blockers": sorted(set(blockers)),
        "paths": paths,
        "dependencies": deps,
        "services": services,
        "compose": compose,
        "volumes": volumes,
        "images": images,
        "database_revision": revision,
        "gates": gates,
        "redis_latch": redis,
        "backup_timer": backup_ok,
        "runtime_health": health,
        "monitor_prerequisites": monitor_prerequisites,
        "monitor_present": {
            n: os.path.exists(f"/etc/systemd/system/{n}") for n in MONITORS if n != "check.py"
        },
    }


@dataclass
class Job:
    operation_id: str
    state: str = "queued"
    code: str = "accepted"
    detail: str = "operation accepted"
    started: float | None = None
    finished: float | None = None
    token: str | None = None
    process: subprocess.Popen[bytes] | None = None
    evidence: dict[str, Any] = None


class Broker:
    def __init__(
        self,
        peer_uid: int,
        peer_gid: int,
        lifetime: int = MAX_LIFETIME,
        socket_path: str = SOCKET,
        audit_path: str = AUDIT,
        require_root: bool = True,
    ):
        if peer_uid <= 0 or peer_gid < 0 or not 0 < lifetime <= MAX_LIFETIME:
            raise ValueError("invalid broker parameters")
        if require_root and os.geteuid() != 0:
            raise BrokerError("E_PREFLIGHT", "broker must run as root")
        self.peer_uid, self.peer_gid, self.lifetime, self.socket_path, self.audit_path = (
            peer_uid,
            peer_gid,
            lifetime,
            socket_path,
            audit_path,
        )
        self.started = time.monotonic()
        self.stop_event = threading.Event()
        self.jobs: dict[str, Job] = {}
        self.lock = threading.RLock()
        self.active: subprocess.Popen[bytes] | None = None
        self.deployment_submitted = False
        self.recurring_prepare_submitted = False
        self.recurring_rollback_submitted = False

    def remaining(self) -> float:
        return self.lifetime - (time.monotonic() - self.started)

    def audit(self, op: str, state: str, code: str) -> None:
        os.makedirs(os.path.dirname(self.audit_path), mode=0o750, exist_ok=True)
        fd = os.open(self.audit_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a", encoding="ascii") as f:
            f.write(
                json.dumps(
                    {
                        "ts": int(time.time()),
                        "operation": op
                        if op
                        in {
                            "diagnostics",
                            "verify_artifacts",
                            "submit_deployment",
                            "prepare_recurring",
                            "verify_recurring",
                            "rollback_recurring",
                            "status",
                        }
                        else "invalid",
                        "state": state if state in STATES else "rejected",
                        "code": code if code in ERRORS else "E_PROTOCOL",
                    },
                    separators=(",", ":"),
                )
                + "\n"
            )

    def frame(self, conn: socket.socket) -> bytes:
        data = bytearray()
        while len(data) <= MAX_REQUEST:
            chunk = conn.recv(min(4096, MAX_REQUEST + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if b"\n" in chunk:
                if data.count(b"\n") != 1 or not data.endswith(b"\n"):
                    raise BrokerError("E_PROTOCOL", "invalid request framing")
                return bytes(data[:-1])
        raise BrokerError("E_PROTOCOL", "incomplete or oversized request")

    def send(self, conn: socket.socket, result: dict[str, Any]) -> None:
        payload = (json.dumps(result, separators=(",", ":")) + "\n").encode()
        if len(payload) > MAX_RESPONSE:
            payload = b'{"ok":false,"code":"E_PROTOCOL","detail":"response too large"}\n'
        conn.sendall(payload)

    def status(self, job: Job) -> dict[str, Any]:
        return {
            "ok": True,
            "operation": job.operation_id,
            "state": job.state,
            "code": job.code,
            "detail": job.detail[:160],
            "started": job.started,
            "finished": job.finished,
            "evidence": job.evidence or {},
        }

    @staticmethod
    def failure_evidence(path: str, process_code: int | None = None) -> dict[str, Any]:
        evidence: dict[str, Any] = {
            "failed_phase": "unknown",
            "script_exit_code": None,
            "error_code": "E_UNKNOWN",
            "last_successful_checkpoint": None,
            "retry_eligibility": "unknown",
        }
        try:
            with open(path, encoding="ascii", errors="ignore") as stream:
                for line in stream:
                    checkpoint = re.search(r"checkpoint=([a-z][a-z0-9-]*)", line)
                    if checkpoint and checkpoint.group(1) in {
                        "preflight",
                        "source-staged",
                        "policy",
                        "backup",
                        "build",
                        "rollback-captured",
                        "rollback-complete",
                        "deployed",
                        "monitor-installed",
                        "monitor-accepted",
                        "verify-complete",
                        "complete",
                    }:
                        evidence["last_successful_checkpoint"] = checkpoint.group(1)
                    failure = re.search(r"failure_exit=([0-9]+)", line)
                    if failure:
                        process_code = int(failure.group(1))
        except (OSError, UnicodeError):
            pass
        if process_code in FAILURE_PHASES:
            evidence["failed_phase"] = FAILURE_PHASES[process_code]
            evidence["script_exit_code"] = process_code
            evidence["error_code"] = FAILURE_CODES[process_code]
        return evidence

    def handle(self, conn: socket.socket) -> None:
        try:
            c = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            if int.from_bytes(c[4:8], "little", signed=True) != self.peer_uid:
                raise BrokerError("E_PROTOCOL", "peer identity rejected")
            request = json.loads(self.frame(conn).decode())
            if not isinstance(request, dict) or set(request) - {"request", "operation_id", "token"}:
                raise BrokerError("E_PROTOCOL", "invalid request schema")
            kind = request.get("request")
            if kind == "status":
                with self.lock:
                    job = self.jobs.get(request.get("operation_id"))
                if job is None:
                    raise BrokerError("E_PROTOCOL", "unknown operation id")
                self.send(conn, self.status(job))
                return
            if kind in {
                "submit_deployment",
                "prepare_recurring",
                "rollback_recurring",
                "verify_recurring",
            }:
                token = request.get("token")
                if kind != "verify_recurring" and (
                    not isinstance(token, str)
                    or not token
                    or len(token) > 8192
                    or any(ord(c) < 32 for c in token)
                ):
                    raise BrokerError("E_AUTH", "invalid token")
                if self.remaining() < DEPLOY_BUDGET + 30:
                    raise BrokerError("E_EXPIRED")
                with self.lock:
                    if any(j.state in {"queued", "running"} for j in self.jobs.values()):
                        raise BrokerError("E_DUPLICATE")
                    if kind == "submit_deployment":
                        if self.deployment_submitted:
                            raise BrokerError("E_DUPLICATE")
                        self.deployment_submitted = True
                        job = Job("deploy-" + uuid.uuid4().hex, token=token)
                        args = (SCRIPT, SCRIPT_SHA, "", kind)
                    else:
                        if kind == "prepare_recurring":
                            if self.recurring_prepare_submitted:
                                raise BrokerError("E_DUPLICATE")
                            self.recurring_prepare_submitted = True
                        if kind == "rollback_recurring":
                            if self.recurring_rollback_submitted:
                                raise BrokerError("E_DUPLICATE")
                            self.recurring_rollback_submitted = True
                        job = Job("recurring-" + uuid.uuid4().hex, token=token)
                        args = (
                            RECURRING_SCRIPT,
                            RECURRING_SCRIPT_SHA,
                            "--verify"
                            if kind == "verify_recurring"
                            else ("--rollback" if kind == "rollback_recurring" else ""),
                            kind,
                        )
                    self.jobs[job.operation_id] = job
                threading.Thread(target=self.run_operation, args=(job, *args), daemon=True).start()
                self.audit(kind, "queued", "accepted")
                self.send(conn, self.status(job))
                return
            if kind == "diagnostics":
                result = diagnostics()
            elif kind == "verify_artifacts":
                result = verify_artifacts()
            else:
                raise BrokerError("E_PROTOCOL", "unsupported operation")
            self.audit(
                kind,
                "completed" if result["ok"] else "failed",
                "completed" if result["ok"] else "E_PREFLIGHT",
            )
            self.send(conn, result)
        except BrokerError as e:
            self.audit("invalid", "rejected", e.code)
            try:
                self.send(conn, {"ok": False, "code": e.code, "detail": str(e)[:160]})
            except OSError:
                pass
        except (OSError, ValueError, json.JSONDecodeError):
            try:
                self.send(conn, {"ok": False, "code": "E_PROTOCOL", "detail": "request rejected"})
            except OSError:
                pass

    def run_deployment(self, job: Job) -> None:
        self.run_operation(job, SCRIPT, SCRIPT_SHA, "", "submit_deployment")

    def run_operation(
        self, job: Job, script: str, script_sha: str, mode: str, operation: str
    ) -> None:
        lock_fd = None
        token_tmp = None
        script_fd = None
        log_path = None
        maintenance_log_path = f"{STATE}/maintenance-{job.operation_id}.log"
        try:
            os.makedirs(SOCKET_DIR, mode=0o750, exist_ok=True)
            lock_fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as e:
                if e.errno in (errno.EACCES, errno.EAGAIN):
                    raise BrokerError("E_DUPLICATE")
                raise
            if self.remaining() < DEPLOY_BUDGET + 10:
                raise BrokerError("E_EXPIRED")
            if not verify_artifacts()["ok"]:
                raise BrokerError("E_PREFLIGHT")
            if operation != "verify_recurring":
                authorize_token(job.token or "")
                os.makedirs(os.path.dirname(TOKEN), mode=0o700, exist_ok=True)
                if os.path.lexists(TOKEN):
                    raise BrokerError("E_PREFLIGHT", "stale protected token exists")
                fd, token_tmp = tempfile.mkstemp(
                    prefix="automation-owner-token.", dir=os.path.dirname(TOKEN)
                )
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(job.token or "")
                os.replace(token_tmp, TOKEN)
                os.chown(TOKEN, 0, 0)
                job.token = None
            with self.lock:
                job.state, job.code, job.detail, job.started = (
                    "running",
                    "running",
                    ERRORS["running"],
                    time.time(),
                )
            script_fd = os.open(script, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            os.lseek(script_fd, 0, os.SEEK_SET)
            h = hashlib.sha256()
            while chunk := os.read(script_fd, 1024 * 1024):
                h.update(chunk)
            if h.hexdigest() != script_sha:
                raise BrokerError("E_PREFLIGHT")
            os.lseek(script_fd, 0, os.SEEK_SET)
            os.makedirs(STATE, mode=0o700, exist_ok=True)
            log_path = f"{STATE}/broker-{job.operation_id}.log"
            log = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            argv = ["/bin/bash", f"/proc/self/fd/{script_fd}"] + ([mode] if mode else [])
            try:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    cwd="/",
                    env={
                        **ENV,
                        "AFFILIATE_OWNER_TOKEN_FILE": TOKEN,
                        "AFFILIATE_MAINTENANCE_LOG": maintenance_log_path,
                    },
                    start_new_session=True,
                    pass_fds=(script_fd,),
                )
            finally:
                os.close(log)
            with self.lock:
                job.process = proc
                self.active = proc
            deadline = time.monotonic() + min(DEPLOY_BUDGET, max(1, self.remaining() - 5))
            interrupted = False
            while proc.poll() is None:
                if self.stop_event.is_set() or time.monotonic() >= deadline:
                    interrupted = True
                    self.interrupt(proc)
                    break
                time.sleep(0.25)
            rc = proc.wait(timeout=30)
            if interrupted:
                raise BrokerError("E_INTERRUPTED")
            if rc:
                raise BrokerError("E_EXEC")
            with self.lock:
                job.state, job.code, job.detail, job.finished = (
                    "completed",
                    "completed",
                    ERRORS["completed"],
                    time.time(),
                )
            self.audit(operation, "completed", "completed")
        except BrokerError as e:
            for path in (TOKEN, token_tmp):
                if path:
                    try:
                        os.unlink(path)
                    except FileNotFoundError:
                        pass
            token_tmp = None
            with self.lock:
                job.state, job.code, job.detail, job.finished, job.evidence = (
                    ("interrupted" if e.code == "E_INTERRUPTED" else "failed"),
                    e.code,
                    str(e),
                    time.time(),
                    self.failure_evidence(maintenance_log_path)
                    if log_path
                    else {
                        "failed_phase": "unknown",
                        "script_exit_code": None,
                        "error_code": e.code,
                        "last_successful_checkpoint": None,
                        "retry_eligibility": "unknown",
                    },
                )
            self.audit(operation, job.state, e.code)
        except Exception:
            for path in (TOKEN, token_tmp):
                if path:
                    try:
                        os.unlink(path)
                    except FileNotFoundError:
                        pass
            token_tmp = None
            with self.lock:
                job.state, job.code, job.detail, job.finished, job.evidence = (
                    "failed",
                    "E_EXEC",
                    ERRORS["E_EXEC"],
                    time.time(),
                    self.failure_evidence(maintenance_log_path),
                )
            self.audit(operation, "failed", "E_EXEC")
        finally:
            with self.lock:
                self.active = None
            for path in (TOKEN, token_tmp):
                if path:
                    try:
                        os.unlink(path)
                    except FileNotFoundError:
                        pass
            if script_fd is not None:
                os.close(script_fd)
            if lock_fd is not None:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)

    @staticmethod
    def interrupt(proc: subprocess.Popen[bytes]) -> None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=20)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

    def serve(self) -> None:
        if os.path.lexists(self.socket_path):
            raise BrokerError("E_PREFLIGHT", "socket already exists")
        os.makedirs(os.path.dirname(self.socket_path), mode=0o750, exist_ok=True)
        os.chown(os.path.dirname(self.socket_path), 0, self.peer_gid)
        os.chmod(os.path.dirname(self.socket_path), 0o750)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener = listener
        listener.bind(self.socket_path)
        os.chown(self.socket_path, self.peer_uid, self.peer_gid)
        os.chmod(self.socket_path, 0o660)
        listener.listen(8)
        listener.settimeout(1)
        try:
            while not self.stop_event.is_set() and self.remaining() > 0:
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                with conn:
                    conn.settimeout(15)
                    self.handle(conn)
            if self.active is not None:
                self.interrupt(self.active)
        finally:
            listener.close()
            try:
                os.unlink(self.socket_path)
            except FileNotFoundError:
                pass
            try:
                os.rmdir(os.path.dirname(self.socket_path))
            except OSError:
                pass


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--serve", action="store_true")
    p.add_argument("--peer-uid", type=int)
    p.add_argument("--peer-gid", type=int)
    p.add_argument("--lifetime", type=int, default=MAX_LIFETIME)
    a = p.parse_args()
    if not a.serve or a.peer_uid is None or a.peer_gid is None:
        p.error("only --serve with peer identity is supported")
    b = Broker(a.peer_uid, a.peer_gid, a.lifetime)
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, lambda *_: b.stop_event.set())
    b.serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
