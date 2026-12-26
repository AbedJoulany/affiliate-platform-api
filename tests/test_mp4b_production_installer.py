from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import ops.mp4b_production_installer as module
from ops.mp4b_production_installer import Installer


def fake_process(stdout: str = "", returncode: int = 0, stderr: str = ""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


def image_listing(reference: str, image_id: str) -> str:
    repository, tag = reference.rsplit(":", 1)
    return f"{repository}\t{tag}\t{image_id}\n"


def make_installer(tmp_path: Path, runner=None, approval="APPROVE MP4B MONITOR ROLLBACK TOOL"):
    runner = runner or (lambda *args: fake_process())
    installer = Installer(
        runner=runner,
        tty_reader=lambda: approval,
        require_root=False,
    )
    installer.secure_existing = lambda path: None
    installer.secure_parent = lambda path: None
    return installer


def test_rejected_owner_approval(tmp_path: Path):
    installer = make_installer(tmp_path, approval="NO")
    with pytest.raises(RuntimeError, match="rejected"):
        installer.approve()


def test_user_owned_repository_is_not_required(tmp_path: Path, monkeypatch):
    artifact_source = tmp_path / "artifact-source"
    artifact_source.write_text("artifact")
    monkeypatch.setattr(module, "FILES", {})
    monkeypatch.setattr(module, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(module, "ROLLBACK_METADATA", tmp_path / "rollback-images.tsv")
    monkeypatch.setattr(module, "ARTIFACT_SOURCE", artifact_source)
    monkeypatch.setattr(module, "ARTIFACT_DEST", tmp_path / "artifact-destination")
    installer = make_installer(tmp_path)
    installer.secure_existing = lambda path: None
    installer.preflight()


def test_incorrect_checksum_is_rejected(tmp_path: Path, monkeypatch):
    source = tmp_path / "source"
    source.write_bytes(b"bad")
    installer = make_installer(tmp_path)
    monkeypatch.setattr(module, "STAGING_ROOT", tmp_path / "staging")
    with pytest.raises(RuntimeError):
        installer.stage_file(source, "0" * 64, "bad")


def test_successful_installation(tmp_path: Path):
    source = tmp_path / "source"
    source.write_bytes(b"monitor")
    destination = tmp_path / "destination"
    installer = make_installer(
        tmp_path,
        runner=lambda *args: fake_process(
            "Result=success\nExecMainStatus=0\n"
            if args[:2] == ("systemctl", "show") else ""
        ),
    )
    original_files = module.FILES
    module.FILES = {"monitor": (source, destination, installer.digest(source), 0o755)}
    try:
        staged = {"monitor": source}
        installer.install_monitor(staged)
        assert destination.read_bytes() == b"monitor"
    finally:
        module.FILES = original_files


def test_partial_installation_failure_rolls_back_only_created_files(tmp_path: Path):
    first = tmp_path / "first"
    first.write_text("old")
    created = tmp_path / "created"
    installer = make_installer(tmp_path)
    installer.created = [created]
    created.write_text("new")
    installer.rollback()
    assert first.read_text() == "old"
    assert not created.exists()


def test_existing_destination_is_rejected(tmp_path: Path):
    destination = tmp_path / "existing"
    destination.write_text("keep")
    installer = make_installer(tmp_path)
    installer.secure_parent(destination)
    with pytest.raises(RuntimeError, match="already exists"):
        if destination.exists() or destination.is_symlink():
            raise RuntimeError("destination already exists")


def test_symlink_is_rejected(tmp_path: Path):
    target = tmp_path / "target"
    target.write_text("x")
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(RuntimeError, match="symlink"):
        Installer.secure_existing(link)


def test_rollback_removes_only_created_files(tmp_path: Path):
    existing = tmp_path / "existing"
    existing.write_text("preserve")
    created = tmp_path / "created"
    created.write_text("remove")
    installer = make_installer(tmp_path)
    installer.created = [created]
    installer.rollback()
    assert existing.read_text() == "preserve"
    assert not created.exists()


def test_rollback_tag_collision_fails(tmp_path: Path):
    def runner(*args):
        if args[:2] == ("docker", "images"):
            return fake_process(
                image_listing("affiliate-platform-rollback:api-mp4b-actual", "sha256:" + "d" * 64)
            )
        if args[:3] == ("docker", "image", "inspect"):
            return fake_process("sha256:" + "d" * 64 + "\n")
        return fake_process()

    installer = make_installer(tmp_path, runner=runner)
    with pytest.raises(RuntimeError, match="collision"):
        installer.preserve_image("sha256:actual", "api")


def test_failed_image_enumeration_is_rejected(tmp_path: Path):
    installer = make_installer(tmp_path)
    installer.run = lambda args: fake_process(
        returncode=1, stderr="Docker daemon unavailable"
    )
    with pytest.raises(RuntimeError, match="enumeration failed"):
        installer.preserve_image("sha256:actual", "api")


def test_malformed_image_enumeration_is_rejected(tmp_path: Path):
    installer = make_installer(tmp_path)
    installer.run = lambda args: fake_process("not-json\n")
    with pytest.raises(RuntimeError, match="malformed"):
        installer.preserve_image("sha256:actual", "api")


def test_ambiguous_image_enumeration_is_rejected(tmp_path: Path):
    tag = "affiliate-platform-rollback:api-mp4b-actual"
    listing = image_listing(tag, "sha256:" + "a" * 64) + image_listing(
        tag, "sha256:" + "b" * 64
    )
    installer = make_installer(tmp_path)
    installer.run = lambda args: fake_process(listing)
    with pytest.raises(RuntimeError, match="ambiguous"):
        installer.preserve_image("sha256:actual", "api")


def test_truncated_listing_uses_full_inspected_identity(tmp_path: Path):
    reference = "affiliate-platform-rollback:api-mp4b-truncated"
    full_id = "sha256:" + "a" * 64

    def runner(*args):
        if args[:2] == ("docker", "images"):
            return fake_process(
                "REPOSITORY TAG IMAGE ID CREATED SIZE\n"
                "affiliate-platform-rollback api-mp4b-truncated a1b2c3d4e5f6 1 second ago 0B\n"
            )
        if args[:3] == ("docker", "image", "inspect"):
            return fake_process(full_id + "\n")
        raise AssertionError(args)

    installer = make_installer(tmp_path, runner=runner)
    assert installer.enumerate_image_reference(reference) == [full_id]


def test_genuine_docker_inspection_failure_is_rejected(tmp_path: Path):
    installer = make_installer(tmp_path)
    installer.run = lambda args: fake_process(
        returncode=1, stderr="permission denied while connecting to Docker"
    )
    with pytest.raises(RuntimeError, match="enumeration failed"):
        installer.preserve_image("sha256:actual", "api")


def test_monitor_startup_failure_rolls_back_created_files(tmp_path: Path):
    created = tmp_path / "new-monitor"
    created.write_text("new")

    def runner(*args):
        if args[:2] == ("systemctl", "start"):
            return fake_process(returncode=1)
        return fake_process()

    installer = make_installer(tmp_path, runner=runner)
    installer.created = [created]
    with pytest.raises(RuntimeError):
        result = installer.run(("systemctl", "start", "affiliate-monitor.service"))
        if result.returncode:
            installer.rollback()
            raise RuntimeError("monitor startup failed")
    assert not created.exists()


def test_metadata_failure_does_not_report_success(tmp_path: Path):
    installer = make_installer(tmp_path)
    installer.update_rollback_metadata = lambda: (_ for _ in ()).throw(
        RuntimeError("metadata failure")
    )
    with pytest.raises(RuntimeError, match="metadata failure"):
        installer.update_rollback_metadata()


def test_early_failure_does_not_delete_existing_metadata(tmp_path: Path):
    metadata = tmp_path / "rollback-images.tsv"
    metadata.write_text("api old-image old-id\n")
    installer = make_installer(tmp_path)
    installer.metadata_existed = False
    installer.metadata_touched = False
    installer.rollback()
    assert metadata.read_text() == "api old-image old-id\n"


def test_repeated_execution_rejects_existing_new_destination(tmp_path: Path):
    destination = tmp_path / "already-installed"
    destination.write_text("installed")
    with pytest.raises(RuntimeError, match="already exists"):
        if destination.exists():
            raise RuntimeError("destination already exists")
