"""Pure state contract for the closed-state monitor companion."""

from __future__ import annotations

from typing import Any


def evaluate(snapshot: dict[str, Any]) -> tuple[str | None, list[str]]:
    failures: list[str] = []
    execution = snapshot.get("execution")
    workspace = snapshot.get("workspace")
    emergency = snapshot.get("emergency")
    latch = snapshot.get("latch")
    worker = snapshot.get("worker")
    worker_ping = snapshot.get("worker_ping")
    beat = snapshot.get("beat")
    schedulers = snapshot.get("schedulers")
    heartbeat = snapshot.get("heartbeat")
    infrastructure = snapshot.get("infrastructure")
    frontend = snapshot.get("frontend")

    closed = execution == "false" and workspace == "false" and emergency == "true"
    active = execution == "true" and workspace == "true" and emergency == "false"
    if not closed and not active:
        failures.append("automation state is mixed or unsupported")
        return None, failures
    if latch != "0":
        failures.append("Redis execution latch is present or unavailable")
    if infrastructure != "pass":
        failures.append("API, database, or Redis probe failed")
    if frontend != "pass":
        failures.append("frontend probe failed")
    if worker != "running":
        failures.append("Worker is not running")
    if worker_ping != "pass":
        failures.append("Worker control-plane ping failed")

    if closed:
        if beat != "exited":
            failures.append("closed automation requires a stopped Beat")
        if schedulers != "0":
            failures.append("closed automation requires zero schedulers")
        return ("closed", failures) if not failures else (None, failures)

    if beat != "running":
        failures.append("active automation requires a running Beat")
    if schedulers != "1":
        failures.append("active automation requires exactly one scheduler")
    if heartbeat != "fresh":
        failures.append("active automation requires a fresh heartbeat")
    return ("active", failures) if not failures else (None, failures)
