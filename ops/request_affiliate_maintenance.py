#!/usr/bin/env python3
"""Unprivileged framed client for the temporary maintenance broker."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

SOCKET = "/run/affiliate-maintenance/broker.sock"
ENV_FILE = os.path.expanduser("~/.config/affiliate-maintenance/admin.env")
MAX_FRAME = 16 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise urllib.error.HTTPError(args[1].full_url, 302, "redirect rejected", {}, None)


def read_env() -> dict[str, str]:
    s = os.lstat(ENV_FILE)
    if not os.path.isfile(ENV_FILE) or stat_uid_mode(s):
        raise RuntimeError("admin.env must be a regular 0600 file owned by the current account")
    parent = os.path.dirname(ENV_FILE)
    while parent != os.path.dirname(parent):
        p = os.lstat(parent)
        if p.st_uid not in {os.getuid(), 0} or p.st_mode & 0o022 or os.path.islink(parent):
            raise RuntimeError("admin.env parent is not protected")
        parent = os.path.dirname(parent)
    values: dict[str, str] = {}
    with open(ENV_FILE, encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, raw = line.partition("=")
            if sep != "=" or key not in {"ADMIN_EMAIL", "ADMIN_PASSWORD"} or key in values:
                raise RuntimeError(f"malformed admin.env entry at line {number}")
            try:
                parsed = shlex.split(raw, comments=False, posix=True)
            except ValueError as exc:
                raise RuntimeError("malformed quoted admin.env value") from exc
            if len(parsed) != 1 or not parsed[0]:
                raise RuntimeError("admin.env values must be one quoted or unquoted field")
            values[key] = parsed[0]
    if set(values) != {"ADMIN_EMAIL", "ADMIN_PASSWORD"}:
        raise RuntimeError("admin.env is incomplete")
    return values


def stat_uid_mode(s):
    return s.st_uid != os.getuid() or s.st_mode & 0o077 != 0


def login(values: dict[str, str]) -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    body = urllib.parse.urlencode(
        {"username": values["ADMIN_EMAIL"], "password": values["ADMIN_PASSWORD"]}
    ).encode()
    request = urllib.request.Request(
        "http://127.0.0.1:8000/api/v1/auth/login",
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Connection": "close"},
    )
    with opener.open(request, timeout=20) as response:
        payload = json.load(response)
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("authentication returned no token")
    return token


def recv_frame(channel: socket.socket) -> dict[str, object]:
    data = bytearray()
    while len(data) <= MAX_FRAME:
        chunk = channel.recv(min(4096, MAX_FRAME + 1 - len(data)))
        if not chunk:
            raise RuntimeError("broker closed before a complete response")
        data.extend(chunk)
        if b"\n" in chunk:
            if data.count(b"\n") != 1 or not data.endswith(b"\n"):
                raise RuntimeError("invalid broker response framing")
            result = json.loads(data[:-1].decode("utf-8"))
            if not isinstance(result, dict):
                raise RuntimeError("invalid broker response")
            return result
    raise RuntimeError("oversized broker response")


def call(payload: dict[str, object], timeout: float = 20) -> dict[str, object]:
    encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode()
    if len(encoded) > MAX_FRAME:
        raise RuntimeError("request too large")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
        channel.settimeout(timeout)
        channel.connect(SOCKET)
        channel.sendall(encoded)
        return recv_frame(channel)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "operation",
        choices=(
            "diagnostics",
            "verify_artifacts",
            "final_deployment",
            "prepare_recurring",
            "verify_recurring",
            "rollback_recurring",
        ),
    )
    args = parser.parse_args()
    if args.operation in {"diagnostics", "verify_artifacts"}:
        result = call({"request": args.operation})
        print(json.dumps(result, separators=(",", ":")))
        return 0 if result.get("ok") is True else 1
    # The token is transported in the framed broker request, never passed to
    # curl or another process as a command-line argument.  Keep it in this
    # process only long enough to submit the fixed broker operation.
    token = ""
    request_name = "submit_deployment" if args.operation == "final_deployment" else args.operation
    if request_name != "verify_recurring":
        token = login(read_env())
    accepted = call({"request": request_name, **({"token": token} if token else {})})
    token = ""
    if accepted.get("ok") is not True:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code": accepted.get("code", "E_PROTOCOL"),
                    "detail": accepted.get("detail", "submission rejected"),
                },
                separators=(",", ":"),
            )
        )
        return 1
    operation_id = accepted.get("operation")
    if not isinstance(operation_id, str):
        raise RuntimeError("broker returned no operation id")
    deadline = time.monotonic() + 55 * 60
    while time.monotonic() < deadline:
        time.sleep(5)
        result = call({"request": "status", "operation_id": operation_id}, timeout=20)
        if result.get("state") in {"completed", "failed", "interrupted", "rejected"}:
            evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
            print(
                json.dumps(
                    {
                        "ok": result.get("state") == "completed",
                        "operation": operation_id,
                        "state": result.get("state"),
                        "code": result.get("code"),
                        "detail": result.get("detail"),
                        "evidence": {
                            key: evidence.get(key)
                            for key in (
                                "failed_phase",
                                "script_exit_code",
                                "error_code",
                                "last_successful_checkpoint",
                                "retry_eligibility",
                            )
                        },
                    },
                    separators=(",", ":"),
                )
            )
            return 0 if result.get("state") == "completed" else 1
    raise RuntimeError("operation status deadline exceeded")


if __name__ == "__main__":
    raise SystemExit(main())
