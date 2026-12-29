from __future__ import annotations

import hashlib
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from ops.mp4b_maintenance import EXPECTED_TOOL_SHA, Maintenance, Result

# The accepted maintenance artifact replaces the canonical pre-profile tool.
# CI uses a shallow checkout, so derive those exact bytes from the checked-in
# corrected source without depending on an unavailable historical commit.
DEPLOYMENT_TOOL = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
MIGRATION_PROFILE = b" --profile automation --profile migration --env-file"
CANONICAL_PROFILE = b" --profile automation --env-file"


def approved_tool_bytes() -> bytes:
    source = DEPLOYMENT_TOOL.read_bytes()
    if source.count(MIGRATION_PROFILE) != 1:
        raise AssertionError("deployment tool must contain exactly one migration profile")
    return source.replace(MIGRATION_PROFILE, CANONICAL_PROFILE, 1)


@pytest.fixture
def operation(tmp_path: Path) -> Maintenance:
    stage = tmp_path / "stage"
    (stage / "ops").mkdir(parents=True)
    (stage / "ops/direct-final-deployment.sh").write_bytes(approved_tool_bytes())
    target = tmp_path / "installed.sh"
    target.write_text("old tool\n", encoding="utf-8")
    state = tmp_path / "state"
    state.mkdir()
    return Maintenance(
        stage=stage, tool=target, state=state, tty_reader=lambda: "APPROVE TOOL REPLACEMENT"
    )


def success_process(stdout: str = ""):
    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")


def failure_process(stderr: str = "failed"):
    return SimpleNamespace(returncode=1, stdout="", stderr=stderr)


def test_successful_tool_replacement(operation: Maintenance) -> None:
    operation.runner = lambda *args, **kwargs: success_process()
    result = Result()
    assert operation.replace_tool(result)
    assert not result.failures
    assert hashlib.sha256(operation.tool.read_bytes()).hexdigest() == EXPECTED_TOOL_SHA
    assert list(operation.state.glob("previous-final-deployment*"))


def test_failed_previous_tool_preservation_never_passes(operation: Maintenance) -> None:
    operation.runner = lambda *args, **kwargs: success_process()
    with patch("ops.mp4b_maintenance.shutil.copy2", side_effect=OSError("backup failed")):
        result = Result()
        assert not operation.replace_tool(result)
        assert result.failures


def test_failed_checksum_never_passes(operation: Maintenance) -> None:
    (operation.stage / "ops/direct-final-deployment.sh").write_text("tampered\n", encoding="utf-8")
    result = Result()
    assert not operation.replace_tool(result)
    assert result.failures


def test_failed_installation_never_passes(operation: Maintenance) -> None:
    operation.runner = lambda *args, **kwargs: success_process()
    with patch("ops.mp4b_maintenance.shutil.copyfile", side_effect=OSError("install failed")):
        result = Result()
        assert not operation.replace_tool(result)
        assert result.failures


def test_failed_atomic_replacement_cleans_temporary_file(operation: Maintenance) -> None:
    operation.runner = lambda *args, **kwargs: success_process()
    with patch("ops.mp4b_maintenance.os.replace", side_effect=OSError("rename failed")):
        result = Result()
        assert not operation.replace_tool(result)
        assert result.failures
        assert not list(operation.tool.parent.glob(".affiliate-final-deployment.*"))


def test_rejected_owner_approval_never_passes(operation: Maintenance) -> None:
    operation.tty_reader = lambda: "NO"
    result = Result()
    assert not operation.replace_tool(result)
    assert result.failures


def test_missing_rollback_image_is_a_failure(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / "rollback-images.tsv").write_text(
        "api missing-api-image\nfrontend missing-frontend-image\n", encoding="utf-8"
    )

    def runner(*args, **kwargs):
        return (
            failure_process() if args[:3] == ("docker", "image", "inspect") else success_process()
        )

    result = Result()
    Maintenance(state=state, runner=runner).verify_rollback(result)
    assert result.failures
    assert "rollback_api" not in result.values


def test_unexpected_database_revision_is_a_failure() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            return success_process("db\n")
        if args[:2] == ("docker", "exec"):
            return success_process("026\n")
        return success_process("db\n")

    result = Result()
    Maintenance(runner=runner).verify_database_and_safety(result)
    assert any("revision" in failure for failure in result.failures)


def test_docker_inspection_failure_is_not_absence() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            return failure_process("docker unavailable")
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_runtime(result)
    assert any("Docker inspection failed" in failure for failure in result.failures)
    assert not any("container absent" in failure for failure in result.failures)


def test_closed_topology_accepts_stopped_beat_without_running_scheduler() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            if "-aq" in args and "celery-worker" in " ".join(args):
                return success_process("worker\n")
            if "-aq" in args and "celery-beat" in " ".join(args):
                return success_process("beat\n")
            if "id=worker" in args:
                return success_process("worker\n")
            return success_process("")
        if args[:2] == ("docker", "inspect"):
            if "worker" in args:
                return success_process("running|0|1|worker-image\n")
            return success_process("exited|0|0|beat-image\n")
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_runtime(result)
    assert result.values["scheduler_count"] == "0"
    assert not any("Beat" in failure for failure in result.failures)


def test_bounded_mode_does_not_require_telegram_environment_override() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            if "db" in " ".join(args):
                return success_process("db\n")
            if "api" in " ".join(args):
                return success_process("api\n")
            if "redis" in " ".join(args):
                return success_process("redis\n")
        if args[:2] == ("docker", "exec"):
            if "version_num" in " ".join(args):
                return success_process("027\n")
            return success_process("0\n")
        if args[:2] == ("docker", "inspect"):
            return success_process(
                "AUTOMATION_EXECUTION_ENABLED=false\n"
                "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false\n"
                "AUTOMATION_EMERGENCY_STOP=true\n"
                "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED=true\n"
                "AUTOMATION_AI_BUDGET_ENABLED=true\n"
                "AI_MAX_ATTEMPTS=1\nALIEXPRESS_MAX_RETRIES=0\n"
            )
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_database_and_safety(result)
    assert not any("TELEGRAM_MAX_RETRIES" in failure for failure in result.failures)


def test_unresolved_monitoring_failure_blocks_readiness() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("systemctl", "show"):
            return success_process("ActiveState=failed\nResult=exit-code\nExecMainStatus=1\n")
        return success_process()

    result = Result()
    assert not Maintenance(runner=runner).verify_monitor(result)
    assert any("monitor service failure" in failure for failure in result.failures)


def test_monitoring_deferral_is_separate_from_core_failures() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("systemctl", "show"):
            return success_process("ActiveState=failed\nResult=exit-code\nExecMainStatus=1\n")
        return success_process()

    result = Result()
    assert not Maintenance(runner=runner).verify_monitor(result, deferred=True)
    assert not result.failures
    assert any("monitor service failure" in failure for failure in result.monitoring_failures)


def test_latch_present_is_a_failure() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            return success_process("id\n")
        if args[:2] == ("docker", "exec"):
            if "version_num" in " ".join(args):
                return success_process("027\n")
            return success_process("1\n")
        if args[:2] == ("docker", "inspect"):
            return success_process(
                "AUTOMATION_EXECUTION_ENABLED=false\n"
                "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false\n"
                "AUTOMATION_EMERGENCY_STOP=true\n"
                "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED=true\n"
                "AUTOMATION_AI_BUDGET_ENABLED=true\n"
                "AI_MAX_ATTEMPTS=1\nALIEXPRESS_MAX_RETRIES=0\n"
                "TELEGRAM_MAX_RETRIES=0\n"
            )
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_database_and_safety(result)
    assert any("latch" in failure for failure in result.failures)


def test_failed_backup_never_reports_verified(tmp_path: Path) -> None:
    backup = tmp_path / "backup.dump"
    checksum = tmp_path / "backup.dump.sha256"
    backup.write_bytes(b"backup")
    checksum.write_text("bad  backup.dump\n", encoding="utf-8")

    def runner(*args, **kwargs):
        if args[:2] == ("sha256sum", "-c"):
            return failure_process("checksum mismatch")
        return success_process()

    result = Result()
    Maintenance(backup=backup, runner=runner).verify_backup(result)
    assert result.failures
    assert "backup" not in result.values


def test_absent_worker_is_distinguished_and_blocks_approved_topology() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            return success_process("")
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_runtime(result)
    assert any("container absent" in failure for failure in result.failures)
    assert not any("Docker inspection failed" in failure for failure in result.failures)


def test_duplicate_beat_is_distinguished_from_absence() -> None:
    def runner(*args, **kwargs):
        if args[:2] == ("docker", "ps"):
            if "-aq" in args and "celery-beat" in " ".join(args):
                return success_process("one\ntwo\n")
            return success_process("")
        return success_process()

    result = Result()
    Maintenance(runner=runner).verify_runtime(result)
    assert any("duplicate celery-beat" in failure for failure in result.failures)


def test_staged_inventory_mismatch_is_a_failure(tmp_path: Path) -> None:
    stage = tmp_path / "stage"
    (stage / "ops").mkdir(parents=True)
    (stage / "ops/direct-final-deployment.sh").write_text("x", encoding="utf-8")
    (stage / "unexpected.txt").write_text("unexpected", encoding="utf-8")
    operation = Maintenance(stage=stage)
    operation.verify_parent_paths = lambda *_: None
    operation._safe_mode = lambda *_: True

    def runner(*args, **kwargs):
        if args[0:4] == ("git", "-C", str(operation.repo), "ls-tree"):
            return success_process("ops/direct-final-deployment.sh\n")
        return success_process("blob\n")

    with patch(
        "pathlib.Path.lstat",
        return_value=SimpleNamespace(st_mode=stat.S_IFREG | 0o444, st_uid=0, st_gid=0),
    ):
        result = Result()
        operation.runner = runner
        operation.verify_stage(result)
    assert any("inventory" in failure for failure in result.failures)


def test_staged_inventory_includes_dockerignore_when_commit_contains_it(tmp_path: Path) -> None:
    stage = tmp_path / "stage"
    (stage / "ops").mkdir(parents=True)
    (stage / "ops/direct-final-deployment.sh").write_text("x", encoding="utf-8")
    (stage / ".dockerignore").write_text(".git", encoding="utf-8")
    operation = Maintenance(stage=stage)
    operation.verify_parent_paths = lambda *_: None
    operation._safe_mode = lambda *_: True

    def runner(*args, **kwargs):
        if args[0:4] == ("git", "-C", str(operation.repo), "ls-tree"):
            return success_process(".dockerignore\nops/direct-final-deployment.sh\n")
        return success_process("blob\n")

    operation.runner = runner
    with patch(
        "pathlib.Path.lstat",
        return_value=SimpleNamespace(st_mode=stat.S_IFREG | 0o444, st_uid=0, st_gid=0),
    ):
        result = Result()
        operation.verify_stage(result)
    assert not any("inventory" in failure for failure in result.failures)


def test_cleanup_variables_are_not_needed_before_failure_cleanup(operation: Maintenance) -> None:
    operation.runner = lambda *args, **kwargs: success_process()
    with patch("ops.mp4b_maintenance.os.replace", side_effect=OSError("rename failed")):
        result = Result()
        operation.replace_tool(result)
    assert not list(operation.tool.parent.glob(".affiliate-final-deployment.*"))
