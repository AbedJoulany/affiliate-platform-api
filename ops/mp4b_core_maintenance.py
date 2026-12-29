#!/usr/bin/python3
"""Expiring fixed-command gate for the approved MP.4B maintenance artifact."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

ARTIFACT = Path(
    "/var/lib/affiliate-maintenance-validation/4704796cc0c27ee8ef662b5abceaf784f1809ab0/ops/mp4b_maintenance.py"
)
ARTIFACT_SHA256 = "bdcdf596ed55b08fa579097aeb7eb27954662e7d76805a41fe719d23d712f715"
HELPER = Path("/usr/local/sbin/affiliate-mp4b-core-maintenance")
SUDOERS = Path("/etc/sudoers.d/affiliate-mp4b-core")
EXPIRY = Path("/var/lib/affiliate-maintenance-validation/mp4b-core.expires")
MAX_LIFETIME = 24 * 60 * 60
SECRET = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|private[_-]?key)"
    r"([:=][^\s,;]+|\s+[^\s,;]+)"
)


def sanitize(value: str) -> str:
    return SECRET.sub(lambda match: f"{match.group(1)}=[REDACTED]", value)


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


def protected_parents(path: Path) -> bool:
    current = path.parent
    while current != current.parent:
        try:
            info = current.lstat()
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_gid != 0:
            return False
        if stat.S_IMODE(info.st_mode) & 0o022:
            return False
        current = current.parent
    return True


def revoke() -> None:
    for path in (SUDOERS, EXPIRY, HELPER):
        try:
            if not path.is_symlink():
                path.unlink(missing_ok=True)
        except OSError:
            pass


def valid() -> bool:
    if not protected(HELPER, 0o700) or not protected(SUDOERS, 0o440):
        return False
    if not protected(EXPIRY, 0o600) or not protected_parents(ARTIFACT):
        return False
    try:
        expires = int(EXPIRY.read_text(encoding="ascii").strip())
        if expires <= int(time.time()) or expires > int(time.time()) + MAX_LIFETIME:
            return False
        digest = hashlib.sha256(ARTIFACT.read_bytes()).hexdigest()
    except (OSError, ValueError):
        return False
    return (
        ARTIFACT.is_file()
        and not ARTIFACT.is_symlink()
        and digest == ARTIFACT_SHA256
        and ARTIFACT.stat().st_uid == 0
        and ARTIFACT.stat().st_gid == 0
        and not stat.S_IMODE(ARTIFACT.stat().st_mode) & 0o022
    )


def main() -> int:
    if os.geteuid() != 0 or len(sys.argv) != 1 or not valid():
        revoke()
        return 4
    try:
        result = subprocess.run(
            ["/usr/bin/python3", str(ARTIFACT), "--replace-tool", "--monitoring-deferred"],
            cwd="/",
            stdin=None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=900,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "PYTHONNOUSERSITE": "1"},
            check=False,
        )
        output = sanitize(result.stdout)
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        return result.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"MP4B_CORE_MAINTENANCE=ERROR:{type(exc).__name__}")
        return 1
    finally:
        revoke()


if __name__ == "__main__":
    raise SystemExit(main())
