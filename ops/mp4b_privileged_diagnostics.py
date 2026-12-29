#!/usr/bin/python3
"""One-shot, fixed-command MP.4B production diagnostics.

Installed only through a reviewed owner operation.  It accepts no arguments,
executes read-only diagnostics, writes a protected sanitized log, and removes
its helper, expiry marker, and sudoers grant before returning.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HELPER = Path("/usr/local/sbin/affiliate-mp4b-privileged-diagnostics")
SUDOERS = Path("/etc/sudoers.d/affiliate-mp4b-diagnostics")
EXPIRY = Path("/var/lib/affiliate-maintenance-validation/mp4b-diagnostics.expires")
LOG = Path("/var/lib/affiliate-maintenance-validation/mp4b-diagnostics.log")
MAX_LIFETIME = 24 * 60 * 60

SECRET = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|private[_-]?key)"
    r"([:=][^\s,;]+|\s+[^\s,;]+)"
)


def sanitize(value: str) -> str:
    return SECRET.sub(lambda match: f"{match.group(1)}=[REDACTED]", value)


def fixed_commands() -> list[tuple[str, list[str]]]:
    return [
        (
            "systemd_show",
            [
                "/usr/bin/systemctl",
                "show",
                "affiliate-monitor.service",
                "affiliate-monitor-worker.service",
                "affiliate-monitor.timer",
                "affiliate-monitor-backup.service",
                "affiliate-backup.timer",
                "affiliate-backup.service",
                "-p",
                "LoadState",
                "-p",
                "ActiveState",
                "-p",
                "SubState",
                "-p",
                "Result",
                "-p",
                "ExecMainStatus",
                "-p",
                "FragmentPath",
                "-p",
                "DropInPaths",
            ],
        ),
        (
            "systemd_journal",
            [
                "/usr/bin/journalctl",
                "-u",
                "affiliate-monitor.service",
                "-u",
                "affiliate-monitor-worker.service",
                "-u",
                "affiliate-monitor-backup.service",
                "-u",
                "affiliate-backup.timer",
                "-n",
                "160",
                "--no-pager",
                "-o",
                "short-iso",
            ],
        ),
        (
            "unit_files",
            [
                "/usr/bin/cat",
                "/etc/systemd/system/affiliate-monitor.service",
                "/etc/systemd/system/affiliate-monitor.service.d/backup.conf",
                "/etc/systemd/system/affiliate-monitor-backup.service",
                "/etc/systemd/system/affiliate-backup.timer",
                "/etc/systemd/system/affiliate-backup.service",
            ],
        ),
        (
            "monitor_files",
            [
                "/usr/bin/stat",
                "-c",
                "%U:%G %a %n",
                "/run/affiliate-monitor-worker",
                "/run/affiliate-monitor-worker/worker.status",
                "/run/affiliate-monitor-backup.status",
                "/usr/local/lib/affiliate-monitor/check.py",
                "/usr/local/lib/affiliate-monitor/sample.py",
                "/etc/systemd/system/affiliate-monitor.service",
                "/etc/systemd/system/affiliate-monitor.service.d/backup.conf",
            ],
        ),
        (
            "installed_hashes",
            [
                "/usr/bin/sha256sum",
                "/usr/local/sbin/affiliate-final-deployment.sh",
                "/usr/local/lib/affiliate-monitor/check.py",
                "/usr/local/lib/affiliate-monitor/sample.py",
            ],
        ),
        (
            "docker_images",
            [
                "/usr/bin/docker",
                "images",
                "--no-trunc",
                "--format",
                "{{.Repository}}:{{.Tag}}|{{.ID}}|{{.CreatedAt}}",
            ],
        ),
    ]


def protected(path: Path, mode: int) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISREG(info.st_mode)
        and info.st_uid == 0
        and info.st_gid == 0
        and stat.S_IMODE(info.st_mode) == mode
    )


def revoke() -> None:
    for path in (SUDOERS, EXPIRY, HELPER):
        try:
            if path.is_symlink():
                continue
            path.unlink(missing_ok=True)
        except OSError:
            pass


def execute(label: str, argv: list[str]) -> tuple[str, int]:
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=30,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
            check=False,
        )
        return f"[{label}] exit={result.returncode}\n{sanitize(result.stdout)}", result.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"[{label}] execution_error={type(exc).__name__}", 1


def write_log(lines: list[str]) -> None:
    LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{LOG.name}.", dir=LOG.parent)
    temporary = Path(name)
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, 0, 0)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, LOG)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    if os.geteuid() != 0 or len(sys.argv) != 1:
        return 2
    try:
        if not protected(SUDOERS, 0o440) or not protected(EXPIRY, 0o600):
            return 3
        expires = int(EXPIRY.read_text(encoding="ascii").strip())
        now = int(time.time())
        if expires <= now or expires > now + MAX_LIFETIME:
            return 4
        lines = ["MP4B_PRIVILEGED_DIAGNOSTICS=START"]
        failures = 0
        for label, command in fixed_commands():
            output, code = execute(label, command)
            lines.append(output)
            failures += code != 0
        ids, code = execute(
            "docker_ids",
            ["/usr/bin/docker", "ps", "-aq", "--no-trunc"],
        )
        lines.append(ids)
        failures += code != 0
        container_ids = [
            line.strip()
            for line in ids.splitlines()
            if not line.strip().startswith("[")
        ]
        if container_ids:
            output, code = execute(
                "docker_inspect",
                [
                    "/usr/bin/docker",
                    "inspect",
                    *container_ids,
                    "--format",
                    "{{.Name}}|{{.Image}}|{{.State.Status}}|{{.RestartCount}}",
                ],
            )
            lines.append(output)
            failures += code != 0
        lines.append("OFFHOST_BACKUP=DEFERRED_BY_OWNER")
        lines.append(f"MP4B_PRIVILEGED_DIAGNOSTICS={'PASS' if failures == 0 else 'PARTIAL'}")
        write_log(lines)
        print("\n".join(lines))
        return 0 if failures == 0 else 5
    finally:
        revoke()


if __name__ == "__main__":
    raise SystemExit(main())
