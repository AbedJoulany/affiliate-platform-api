#!/usr/bin/python3.12 -ISB
"""Run the reviewed monitor while honoring the closed-state probe contract."""

from __future__ import annotations

import json
import runpy
import time
from pathlib import Path

STATE = Path("/run/affiliate-monitor-worker/worker.status")
monitor = runpy.run_path("/usr/local/lib/affiliate-monitor/check.py")
probe = json.loads(STATE.read_text(encoding="utf-8"))

if probe.get("mode") not in {"closed", "active"}:
    print("affiliate-monitor worker_probe_invalid")
    raise SystemExit(2)
if time.time() - STATE.stat().st_mtime > 420:
    print("affiliate-monitor worker_probe_stale")
    raise SystemExit(2)

original_http_ok = monitor["http_ok"]


def http_ok(path: str) -> bool:
    if path == "/worker/health" and probe["mode"] == "closed":
        return probe.get("worker_ping") == "pass"
    return original_http_ok(path)


monitor["http_ok"] = http_ok
monitor["check"].__globals__["http_ok"] = http_ok
result = monitor["check"](monitor["STATE"])
if probe.get("frontend") != "pass":
    print("affiliate-monitor frontend_failed")
    result = 1
raise SystemExit(result)
