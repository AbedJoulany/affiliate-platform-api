from __future__ import annotations

import time
from pathlib import Path

import ops.mp4b_privileged_diagnostics as diagnostics


def test_sudoers_is_exact_no_argument_grant():
    text = Path("ops/mp4b_privileged_diagnostics.sudoers").read_text()
    assert '""' in text
    assert "NOPASSWD" in text
    assert "affiliate-mp4b-privileged-diagnostics" in text


def test_fixed_commands_have_no_shell_and_are_read_only():
    for _, command in diagnostics.fixed_commands():
        assert command[0].startswith("/")
        assert command[0] not in {"/bin/sh", "/bin/bash", "/usr/bin/sh", "/usr/bin/bash"}
        assert "-c" not in command or command[0] not in {"/bin/sh", "/bin/bash", "/usr/bin/sh", "/usr/bin/bash"}


def test_sanitize_removes_secret_values():
    result = diagnostics.sanitize("TOKEN=abc PASSWORD secret API_KEY:xyz")
    assert "abc" not in result
    assert "secret" not in result
    assert "xyz" not in result
    assert "[REDACTED]" in result


def test_one_shot_diagnostics_revokes_interface(tmp_path: Path, monkeypatch):
    helper = tmp_path / "helper"
    sudoers = tmp_path / "sudoers"
    expiry = tmp_path / "expiry"
    log = tmp_path / "diagnostics.log"
    for path, mode in ((helper, 0o700), (sudoers, 0o440), (expiry, 0o600)):
        path.write_text("x")
        path.chmod(mode)
    expiry.write_text(str(int(time.time()) + 3600))
    monkeypatch.setattr(diagnostics, "HELPER", helper)
    monkeypatch.setattr(diagnostics, "SUDOERS", sudoers)
    monkeypatch.setattr(diagnostics, "EXPIRY", expiry)
    monkeypatch.setattr(diagnostics, "LOG", log)
    monkeypatch.setattr(diagnostics, "protected", lambda path, mode: True)
    monkeypatch.setattr(diagnostics.os, "geteuid", lambda: 0)
    monkeypatch.setattr(diagnostics.os, "fchown", lambda fd, uid, gid: None)
    monkeypatch.setattr(diagnostics.sys, "argv", ["helper"])
    monkeypatch.setattr(diagnostics, "fixed_commands", lambda: [])
    monkeypatch.setattr(
        diagnostics,
        "execute",
        lambda label, command: ("[docker_ids] exit=0\n", 0),
    )

    assert diagnostics.main() == 0
    assert log.exists()
    assert not helper.exists()
    assert not sudoers.exists()
    assert not expiry.exists()
    assert "OFFHOST_BACKUP=DEFERRED_BY_OWNER" in log.read_text()


def test_expired_interface_revokes_without_running_commands(tmp_path: Path, monkeypatch):
    helper = tmp_path / "helper"
    sudoers = tmp_path / "sudoers"
    expiry = tmp_path / "expiry"
    for path, mode in ((helper, 0o700), (sudoers, 0o440), (expiry, 0o600)):
        path.write_text("x")
        path.chmod(mode)
    expiry.write_text(str(int(time.time()) - 1))
    monkeypatch.setattr(diagnostics, "HELPER", helper)
    monkeypatch.setattr(diagnostics, "SUDOERS", sudoers)
    monkeypatch.setattr(diagnostics, "EXPIRY", expiry)
    monkeypatch.setattr(diagnostics, "protected", lambda path, mode: True)
    monkeypatch.setattr(diagnostics.os, "geteuid", lambda: 0)
    monkeypatch.setattr(diagnostics.sys, "argv", ["helper"])

    assert diagnostics.main() == 4
    assert not helper.exists()
    assert not sudoers.exists()
    assert not expiry.exists()
