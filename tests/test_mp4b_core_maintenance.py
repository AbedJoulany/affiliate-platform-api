from __future__ import annotations

import time
from pathlib import Path

import ops.mp4b_core_maintenance as gate


def test_sudoers_grants_only_exact_no_argument_wrapper():
    text = Path("ops/mp4b_core_maintenance.sudoers").read_text()
    assert '""' in text
    assert "mp4b-core-maintenance" in text
    assert "python" not in text
    assert "bash" not in text


def test_expired_gate_revokes_without_running_artifact(tmp_path: Path, monkeypatch):
    helper = tmp_path / "helper"
    sudoers = tmp_path / "sudoers"
    expiry = tmp_path / "expiry"
    for path, mode in ((helper, 0o700), (sudoers, 0o440), (expiry, 0o600)):
        path.write_text("x")
        path.chmod(mode)
    expiry.write_text(str(int(time.time()) - 1))
    monkeypatch.setattr(gate, "HELPER", helper)
    monkeypatch.setattr(gate, "SUDOERS", sudoers)
    monkeypatch.setattr(gate, "EXPIRY", expiry)
    monkeypatch.setattr(gate.os, "geteuid", lambda: 0)

    assert gate.main() == 4
    assert not helper.exists()
    assert not sudoers.exists()
    assert not expiry.exists()


def test_valid_gate_invokes_only_pinned_artifact_and_revokes(tmp_path: Path, monkeypatch):
    helper = tmp_path / "helper"
    sudoers = tmp_path / "sudoers"
    expiry = tmp_path / "expiry"
    artifact = tmp_path / "artifact.py"
    artifact.write_text("approved")
    digest = __import__("hashlib").sha256(artifact.read_bytes()).hexdigest()
    for path, mode in ((helper, 0o700), (sudoers, 0o440), (expiry, 0o600), (artifact, 0o700)):
        if not path.exists():
            path.write_text("x")
        path.chmod(mode)
    expiry.write_text(str(int(time.time()) + 3600))
    monkeypatch.setattr(gate, "HELPER", helper)
    monkeypatch.setattr(gate, "SUDOERS", sudoers)
    monkeypatch.setattr(gate, "EXPIRY", expiry)
    monkeypatch.setattr(gate, "ARTIFACT", artifact)
    monkeypatch.setattr(gate, "ARTIFACT_SHA256", digest)
    monkeypatch.setattr(gate.os, "geteuid", lambda: 0)
    monkeypatch.setattr(gate.sys, "argv", ["gate"])
    monkeypatch.setattr(gate, "valid", lambda: True)
    calls = []

    class Result:
        returncode = 0
        stdout = "TOOL_REPLACEMENT=PASS\n"

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return Result()

    monkeypatch.setattr(gate.subprocess, "run", fake_run)
    assert gate.main() == 0
    assert calls[0][0][0] == [
        "/usr/bin/python3",
        str(artifact),
        "--replace-tool",
        "--monitoring-deferred",
    ]
    assert not helper.exists()
    assert not sudoers.exists()
    assert not expiry.exists()


def test_artifact_path_uses_full_immutable_validation_commit():
    assert "4704796cc0c27ee8ef662b5abceaf784f1809ab0" in str(gate.ARTIFACT)
