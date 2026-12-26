"""Transactional owner-authenticated MP.4B production installer.

This installer does not inspect Git as root.  Expected hashes are derived from
the immutable validation commit in the trusted development environment and are
embedded below.  It installs only the accepted monitor files, preserves prior
monitor and rollback metadata, then invokes the accepted maintenance artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

COMMIT = "0fe0f00335f90258a1c674ef4d5e5fe93bf2f92f"
APPROVAL = "APPROVE MP4B MONITOR ROLLBACK TOOL"
SOURCE_ROOT = Path("/home/abedallahj")
MONITOR_ROOT = Path("/usr/local/lib/affiliate-monitor")
SYSTEMD_ROOT = Path("/etc/systemd/system")
DROPIN_ROOT = SYSTEMD_ROOT / "affiliate-monitor.service.d"
STATE_ROOT = Path("/var/lib/affiliate-direct-deployment")
STAGING_ROOT = Path(
    "/var/lib/affiliate-maintenance-validation/"
    "0fe0f00335f90258a1c674ef4d5e5fe93bf2f92f"
)
ARTIFACT_SOURCE = SOURCE_ROOT / "mp4b_maintenance.py.f7b546c"
ARTIFACT_DEST = STAGING_ROOT / "ops/mp4b_maintenance.py"
ROLLBACK_METADATA = STATE_ROOT / "rollback-images.tsv"

FILES = {
    "contract": (
        SOURCE_ROOT / "affiliate_monitor_contract.py",
        MONITOR_ROOT / "affiliate_monitor_contract.py",
        "c69b72b5665f22ba54c4fc4c552b438c8e2b1b5120ad0d8ad66f5ad62f9d2e80",
        0o644,
    ),
    "probe": (
        SOURCE_ROOT / "affiliate-monitor-worker-probe.py",
        MONITOR_ROOT / "worker_probe.py",
        "2d42ac53999e512b5e7ee05c60bafab06a09f571276529d8dc6c6e1a8ff1c2ad",
        0o755,
    ),
    "service": (
        SOURCE_ROOT / "affiliate-monitor-worker.service",
        SYSTEMD_ROOT / "affiliate-monitor-worker.service",
        "a159cee2bfc0447a50734cd18446b8473bc48401cbf660fe0981e277014ff0aa",
        0o644,
    ),
    "dropin": (
        SOURCE_ROOT / "affiliate-monitor-worker.conf",
        DROPIN_ROOT / "worker-probe.conf",
        "b4dcd16fafce18476b5ef5e04397a2adae34cd753be4f130a18bdb90ce232294",
        0o644,
    ),
    "wrapper": (
        SOURCE_ROOT / "affiliate-monitor-closed-aware.py",
        MONITOR_ROOT / "closed_aware.py",
        "1da3114b262e421b9bdeb946a784eb53ebe62902a9238d3dfdeb94a7e04a39c7",
        0o755,
    ),
}


@dataclass
class Installer:
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None
    tty_reader: Callable[[], str] | None = None
    require_root: bool = True
    created: list[Path] = field(default_factory=list)
    created_tags: list[str] = field(default_factory=list)
    transaction_dir: Path | None = None
    previous_metadata: bytes | None = None
    metadata_existed: bool = False
    metadata_temp: Path | None = None
    metadata_touched: bool = False

    def run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        if self.runner is not None:
            return self.runner(*args)
        return subprocess.run(args, text=True, capture_output=True, check=False)

    @staticmethod
    def digest(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def secure_existing(path: Path) -> None:
        current = path
        while True:
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise RuntimeError(f"symlink in protected path: {current}")
            if info.st_uid != 0 or info.st_gid != 0:
                raise RuntimeError(f"protected path is not root-owned: {current}")
            if stat.S_IMODE(info.st_mode) & 0o022:
                raise RuntimeError(f"protected path is writable by group/other: {current}")
            if current == current.parent:
                return
            current = current.parent

    def secure_parent(self, path: Path) -> None:
        parent = path.parent
        if not parent.exists():
            raise RuntimeError(f"protected parent does not exist: {parent}")
        self.secure_existing(parent)

    def preflight(self) -> None:
        if self.require_root and os.geteuid() != 0:
            raise RuntimeError("installer requires root authentication")
        for _, (_, destination, _, _) in FILES.items():
            self.secure_parent(destination)
            if destination.exists() or destination.is_symlink():
                raise RuntimeError(f"destination already exists: {destination}")
        self.secure_parent(ARTIFACT_DEST)
        self.secure_existing(STATE_ROOT)
        if ROLLBACK_METADATA.exists() or ROLLBACK_METADATA.is_symlink():
            if ROLLBACK_METADATA.is_symlink():
                raise RuntimeError("rollback metadata is a symlink")
            info = ROLLBACK_METADATA.stat()
            if info.st_uid != 0 or info.st_gid != 0 or stat.S_IMODE(info.st_mode) & 0o022:
                raise RuntimeError("rollback metadata is not protected")
        if not ARTIFACT_SOURCE.is_file() or ARTIFACT_SOURCE.is_symlink():
            raise RuntimeError("maintenance artifact source is missing or symlinked")

    def stage_file(self, source: Path, expected: str, name: str) -> Path:
        destination = STAGING_ROOT / "incoming" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.parent.is_dir():
            raise RuntimeError("staging parent is invalid")
        if destination.exists() or destination.is_symlink():
            raise RuntimeError(f"staging destination already exists: {destination}")
        shutil.copyfile(source, destination)
        if os.geteuid() == 0:
            os.chown(destination, 0, 0)
        os.chmod(destination, 0o600)
        self.created.append(destination)
        if self.digest(destination) != expected:
            raise RuntimeError(f"checksum mismatch for {name}")
        return destination

    def stage_inputs(self) -> dict[str, Path]:
        self.secure_parent(STAGING_ROOT)
        STAGING_ROOT.mkdir(parents=True, exist_ok=True)
        os.chown(STAGING_ROOT, 0, 0)
        os.chmod(STAGING_ROOT, 0o700)
        self.secure_existing(STAGING_ROOT)
        staged = {
            name: self.stage_file(source, expected, name)
            for name, (source, _, expected, _) in FILES.items()
        }
        artifact = self.stage_file(
            ARTIFACT_SOURCE,
            "21da97660e0fd0c90a04d8ff76043f23f4210996e0c4cd3dc6424e2c11c00061",
            "mp4b_maintenance.py",
        )
        artifact_target = ARTIFACT_DEST
        self.secure_parent(artifact_target)
        if artifact_target.exists() or artifact_target.is_symlink():
            if self.digest(artifact_target) != self.digest(artifact):
                raise RuntimeError("protected artifact destination differs")
        else:
            shutil.copyfile(artifact, artifact_target)
            os.chown(artifact_target, 0, 0)
            os.chmod(artifact_target, 0o600)
            self.created.append(artifact_target)
        if self.digest(artifact_target) != self.digest(artifact):
            raise RuntimeError("protected artifact checksum mismatch")
        return staged

    def approve(self) -> None:
        reader = self.tty_reader
        answer = reader() if reader is not None else input(f"Type {APPROVAL}: ")
        if answer.strip() != APPROVAL:
            raise RuntimeError("owner approval rejected")

    def preserve_metadata(self) -> None:
        self.metadata_existed = ROLLBACK_METADATA.exists()
        if self.metadata_existed:
            self.previous_metadata = ROLLBACK_METADATA.read_bytes()

    def image_id(self, container: str) -> str:
        result = self.run(("docker", "inspect", "-f", "{{.Image}}", container))
        if result.returncode or not result.stdout.strip():
            raise RuntimeError("container image inspection failed")
        return result.stdout.strip()

    def enumerate_image_reference(self, reference: str) -> list[str]:
        result = self.run(
            (
                "docker",
                "images",
            )
        )
        if result.returncode:
            detail = " ".join(
                part.strip() for part in (result.stdout, result.stderr) if part.strip()
            )
            raise RuntimeError(f"rollback tag enumeration failed: {reference}: {detail[:400]}")
        listed_ids: list[str] = []
        for line in result.stdout.splitlines():
            fields = line.split()
            if fields[:2] == ["REPOSITORY", "TAG"]:
                continue
            if len(fields) < 3:
                raise RuntimeError(f"malformed rollback tag enumeration: {reference}")
            repository, tag, image_id = fields[:3]
            if f"{repository}:{tag}" != reference:
                continue
            if not image_id:
                raise RuntimeError(f"malformed rollback image ID: {reference}")
            listed_ids.append(image_id)
        if len(listed_ids) > 1:
            raise RuntimeError(f"ambiguous rollback tag enumeration: {reference}")
        if not listed_ids:
            return []
        inspected = self.run(("docker", "image", "inspect", "-f", "{{.Id}}", reference))
        full_id = inspected.stdout.strip()
        if inspected.returncode or not full_id.startswith("sha256:") or len(full_id) != 71:
            raise RuntimeError(f"rollback image identity verification failed: {reference}")
        return [full_id]

    def inspect_image_reference(self, reference: str) -> str:
        inspected = self.run(("docker", "image", "inspect", "-f", "{{.Id}}", reference))
        values = inspected.stdout.splitlines()
        if inspected.returncode or len(values) != 1:
            detail = " ".join(
                part.strip() for part in (inspected.stdout, inspected.stderr) if part.strip()
            )
            raise RuntimeError(
                f"rollback image identity verification failed: {reference}: {detail[:400]}"
            )
        image_id = values[0].strip()
        if not image_id.startswith("sha256:") or len(image_id) != 71:
            raise RuntimeError(f"malformed rollback image identity: {reference}")
        return image_id

    def preserve_image(self, image_id: str, role: str) -> str:
        tag = f"affiliate-platform-rollback:{role}-mp4b-{image_id.removeprefix('sha256:')[:16]}"
        existing = self.enumerate_image_reference(tag)
        if len(existing) > 1:
            raise RuntimeError(f"ambiguous rollback tag enumeration: {tag}")
        if existing:
            if existing[0] != image_id:
                raise RuntimeError(f"rollback tag collision: {tag}")
            return tag
        tagged = self.run(("docker", "tag", image_id, tag))
        if tagged.returncode:
            raise RuntimeError(f"cannot create rollback tag: {tag}")
        self.created_tags.append(tag)
        check = self.inspect_image_reference(tag)
        if check != image_id:
            raise RuntimeError(f"rollback tag verification failed: {tag}")
        return tag

    def update_rollback_metadata(self) -> None:
        self.preserve_metadata()
        api = self.run(
            ("docker", "ps", "-q", "--filter",
             "label=com.docker.compose.project=affiliate-home", "--filter",
             "label=com.docker.compose.service=api")
        )
        frontend = self.run(
            ("docker", "ps", "-q", "--filter",
             "label=com.docker.compose.project=affiliate-home", "--filter",
             "label=com.docker.compose.service=frontend")
        )
        api_ids = [line for line in api.stdout.splitlines() if line]
        frontend_ids = [line for line in frontend.stdout.splitlines() if line]
        if api.returncode or frontend.returncode or len(api_ids) != 1 or len(frontend_ids) != 1:
            raise RuntimeError("API/frontend container cardinality failed")
        api_id = self.image_id(api_ids[0])
        frontend_id = self.image_id(frontend_ids[0])
        api_tag = self.preserve_image(api_id, "api")
        frontend_tag = self.preserve_image(frontend_id, "frontend")
        old = self.previous_metadata.decode() if self.previous_metadata is not None else ""
        lines = [
            line for line in old.splitlines()
            if line.split()[:1] not in (("api",), ("frontend",))
        ]
        lines += [f"api {api_tag} {api_id}", f"frontend {frontend_tag} {frontend_id}"]
        temporary = ROLLBACK_METADATA.with_name(f".{ROLLBACK_METADATA.name}.{os.getpid()}.tmp")
        self.metadata_temp = temporary
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chown(temporary, 0, 0)
        os.chmod(temporary, 0o600)
        self.secure_parent(temporary)
        self.metadata_touched = True
        os.replace(temporary, ROLLBACK_METADATA)
        self.metadata_temp = None

    def install_monitor(self, staged: dict[str, Path]) -> None:
        for name, (_, destination, _, mode) in FILES.items():
            source = staged[name]
            shutil.copyfile(source, destination)
            if os.geteuid() == 0:
                os.chown(destination, 0, 0)
            os.chmod(destination, mode)
            self.created.append(destination)
            if self.digest(destination) != self.digest(source):
                raise RuntimeError(f"installed checksum mismatch: {destination}")
        reload_result = self.run(("systemctl", "daemon-reload"))
        if reload_result.returncode:
            raise RuntimeError("systemd daemon-reload failed")
        start_result = self.run(("systemctl", "start", "affiliate-monitor.service"))
        if start_result.returncode:
            raise RuntimeError("monitor startup failed")
        status = self.run(
            ("systemctl", "show", "affiliate-monitor.service", "-p", "Result",
             "-p", "ExecMainStatus")
        )
        if (
            status.returncode
            or "Result=success" not in status.stdout
            or "ExecMainStatus=0" not in status.stdout
        ):
            raise RuntimeError("monitor verification failed")

    def rollback(self) -> None:
        if self.metadata_temp is not None:
            try:
                self.metadata_temp.unlink()
            except OSError:
                pass
        for path in reversed(self.created):
            try:
                if path.is_file() or path.is_symlink():
                    path.unlink()
            except OSError:
                pass
        for tag in self.created_tags:
            self.run(("docker", "image", "rm", "-f", tag))
        if self.metadata_touched and self.previous_metadata is not None:
            temporary = ROLLBACK_METADATA.with_name(
                f".{ROLLBACK_METADATA.name}.{os.getpid()}.restore"
            )
            temporary.write_bytes(self.previous_metadata)
            os.chown(temporary, 0, 0)
            os.chmod(temporary, 0o600)
            os.replace(temporary, ROLLBACK_METADATA)
        elif self.metadata_touched and not self.metadata_existed and ROLLBACK_METADATA.exists():
            ROLLBACK_METADATA.unlink()
        self.run(("systemctl", "daemon-reload"))

    def execute(self) -> None:
        self.preflight()
        try:
            staged = self.stage_inputs()
            self.approve()
            self.update_rollback_metadata()
            self.install_monitor(staged)
            subprocess.run(
                ("/usr/bin/python3", str(ARTIFACT_DEST), "--replace-tool"),
                check=True,
            )
        except Exception:
            self.rollback()
            raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        parser.error("--execute is required")
    try:
        Installer().execute()
    except Exception as exc:
        print(f"MP4B_INSTALLER=BLOCKED: {exc}", file=sys.stderr)
        return 1
    print("MP4B_INSTALLER=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
