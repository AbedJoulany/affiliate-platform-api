#!/usr/bin/python3.12 -ISB
"""Fail-closed administrator alert sender for the local monitor.

This process has its own Telegram bot credential and never calls the marketing
publisher. It sends only fixed, redacted state summaries and suppresses
duplicate fingerprints during the cooldown window.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

STATE = Path("/var/lib/affiliate-admin-alert")
MONITOR_STATE = Path("/var/lib/affiliate-monitor/latest.json")
COOLDOWN = 900


def read_credential(name: str) -> str | None:
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if not directory:
        return None
    path = Path(directory) / name
    try:
        value = path.read_text().strip()
    except OSError:
        return None
    return value or None


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as handle:
        json.dump(value, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def send_message(token: str, chat_id: str, text: str) -> None:
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + token + "/sendMessage",
        data=payload,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.loads(response.read(8193))
    if result.get("ok") is not True:
        raise RuntimeError("telegram_alert_rejected")


def main() -> int:
    monitor = load_json(MONITOR_STATE)
    issues = monitor.get("issues")
    if not isinstance(issues, list) or any(
        not isinstance(item, str) or len(item) > 80 for item in issues
    ):
        print("admin-alert monitor-state-invalid")
        return 0
    issues = sorted(set(issues))
    previous = load_json(STATE / "state.json")
    now = int(time.time())
    token = read_credential("telegram_env")
    chat_id = read_credential("telegram_chat_id")
    if not token or not chat_id:
        print("admin-alert not-configured")
        return 0
    if not token.startswith("TELEGRAM_ALERT_BOT_TOKEN="):
        print("admin-alert credential-invalid")
        return 0
    token = token.partition("=")[2].strip().strip('"').strip("'")
    if not token:
        print("admin-alert credential-invalid")
        return 0

    fingerprint = ",".join(issues)
    previous_fingerprint = previous.get("fingerprint")
    last_attempt = previous.get("last_attempt", 0)
    if issues:
        if (
            previous.get("active") is True
            and previous_fingerprint == fingerprint
            and isinstance(last_attempt, int)
            and now - last_attempt < COOLDOWN
        ):
            print("admin-alert suppressed")
            return 0
        message = (
            "affiliate-server monitor failure\n"
            f"UTC epoch: {now}\n"
            f"failure class: {fingerprint}\n"
            "recovery state: unresolved"
        )
        write_json(
            STATE / "state.json",
            {"active": True, "fingerprint": fingerprint, "last_attempt": now},
        )
        try:
            send_message(token, chat_id, message)
        except Exception:
            print("admin-alert delivery-unconfirmed")
            return 0
        write_json(
            STATE / "state.json",
            {
                "active": True,
                "fingerprint": fingerprint,
                "last_attempt": now,
                "last_sent": now,
            },
        )
        print("admin-alert sent")
        return 0

    if previous.get("active") is True:
        previous_attempt = previous.get("last_attempt", 0)
        if isinstance(previous_attempt, int) and now - previous_attempt < COOLDOWN:
            print("admin-alert suppressed")
            return 0
        try:
            send_message(
                token,
                chat_id,
                "affiliate-server monitor recovery\n"
                f"UTC epoch: {now}\n"
                "failure class: cleared\n"
                "recovery state: healthy",
            )
        except Exception:
            write_json(
                STATE / "state.json",
                {"active": True, "fingerprint": previous_fingerprint, "last_attempt": now},
            )
            print("admin-alert recovery-unconfirmed")
            return 0
        write_json(STATE / "state.json", {"active": False, "recovered_at": now})
        print("admin-alert recovery-sent")
        return 0
    print("admin-alert clear")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
