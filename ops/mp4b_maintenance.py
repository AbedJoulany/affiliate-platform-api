"""MP.4B closed-state maintenance validation and tool replacement.

This operation never deploys, migrates, starts services, or opens automation.
All production paths are overridable only by tests through ``Maintenance``
constructor arguments; the command-line defaults are the approved paths.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

CANDIDATE = "1c3978860432b4ff9af160dbace0d76e03183134"
# 267448... is the Windows CRLF working-tree digest previously reported.  The
# immutable Git blob archived on Linux is LF-normalized and hashes differently.
# This canonical digest is the only value accepted for the staged Linux tool.
EXPECTED_TOOL_SHA = "68cdb4703386adc0e9f32cf904e9de86acccc77b0daa944918e1bc6337fa884b"
REPORTED_WORKTREE_TOOL_SHA = "26744889f05c6f96b6a99e05116cc035be6e03959defeb25877d526bc0439ea9"
DEFAULT_REPO = Path("/home/abedallahj/projects/affiliate-platform-api")
DEFAULT_STAGE = Path(f"/var/lib/affiliate-releases/{CANDIDATE}")
DEFAULT_STATE = Path("/var/lib/affiliate-direct-deployment")
DEFAULT_TOOL = Path("/usr/local/sbin/affiliate-final-deployment.sh")
DEFAULT_BACKUP = DEFAULT_STATE / f"pre-{CANDIDATE}.mp4b.dump"
PROJECT = "affiliate-home"
LATCH_KEY = "product-a:automation:execution-enabled"


@dataclass
class Result:
    failures: list[str] = field(default_factory=list)
    monitoring_failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)

    def fail(self, message: str) -> None:
        self.failures.append(message)

    def fail_monitoring(self, message: str) -> None:
        self.monitoring_failures.append(message)


@dataclass
class Maintenance:
    repo: Path = DEFAULT_REPO
    stage: Path = DEFAULT_STAGE
    state: Path = DEFAULT_STATE
    tool: Path = DEFAULT_TOOL
    backup: Path = DEFAULT_BACKUP
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None
    tty_reader: Callable[[], str] | None = None

    def run(
        self,
        args: Sequence[str],
        *,
        check: bool = False,
        input_data: bytes | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if self.runner is not None:
            return self.runner(*args, check=check, input_data=input_data)
        return subprocess.run(
            args,
            input=input_data,
            text=input_data is None,
            capture_output=True,
            check=check,
        )

    def command(self, *args: str, check: bool = False) -> str:
        result = self.run(args, check=check)
        if result.returncode != 0 and check:
            raise RuntimeError(f"command failed: {shlex.join(args)}")
        return result.stdout.strip()

    @staticmethod
    def _safe_mode(path: Path) -> bool:
        mode = stat.S_IMODE(path.stat().st_mode)
        return not bool(mode & 0o022)

    def verify_parent_paths(self, path: Path, result: Result) -> None:
        current = path
        while current != current.parent:
            try:
                info = current.lstat()
            except OSError as exc:
                result.fail(f"missing protected path {current}: {exc}")
                return
            if stat.S_ISLNK(info.st_mode):
                result.fail(f"symlink in protected path: {current}")
            if info.st_uid != 0 or info.st_gid != 0:
                result.fail(f"non-root protected path: {current}")
            if not self._safe_mode(current):
                result.fail(f"group/other-writable protected path: {current}")
            current = current.parent

    def verify_stage(self, result: Result) -> None:
        if not self.stage.is_dir():
            result.fail("immutable release stage is missing")
            return
        self.verify_parent_paths(self.stage, result)
        if not self.stage.is_absolute():
            result.fail("stage path is not absolute")
        try:
            expected = self.command(
                "git", "-C", str(self.repo), "ls-tree", "-r", "--name-only", CANDIDATE
            )
        except Exception as exc:
            result.fail(f"cannot inspect immutable commit: {exc}")
            return
        expected_files = {line for line in expected.splitlines() if line}
        actual_files = {
            str(path.relative_to(self.stage)).replace(os.sep, "/")
            for path in self.stage.rglob("*")
            if path.is_file()
        }
        if expected_files != actual_files:
            result.fail("staged file inventory differs from immutable commit")
        for relative in sorted(expected_files):
            staged = self.stage / relative
            if not staged.is_file():
                result.fail(f"missing staged file: {relative}")
                continue
            try:
                expected_blob = self.command(
                    "git", "-C", str(self.repo), "rev-parse", f"{CANDIDATE}:{relative}"
                )
                actual_blob = self.command("git", "hash-object", str(staged))
                if expected_blob != actual_blob:
                    result.fail(f"staged content mismatch: {relative}")
            except Exception as exc:
                result.fail(f"cannot verify staged file {relative}: {exc}")
        required = (
            "alembic/versions/028_two_day_automation_pilot.py",
            "ops/direct-final-deployment.sh",
            "docker-compose.supervised.yml",
            "docker-compose.automation.yml",
            "Dockerfile",
            "frontend/Dockerfile",
        )
        for relative in required:
            if not (self.stage / relative).is_file():
                result.fail(f"required staged file missing: {relative}")
        for path in self.stage.rglob("*"):
            try:
                info = path.lstat()
            except OSError as exc:
                result.fail(f"cannot inspect staged path {path}: {exc}")
                continue
            if stat.S_ISLNK(info.st_mode):
                result.fail(f"staged symlink present: {path}")
            if info.st_uid != 0 or info.st_gid != 0:
                result.fail(f"staged path is not root-owned: {path}")
            if not self._safe_mode(path):
                result.fail(f"staged path is group/other-writable: {path}")
            if path.name in {".env"} or path.suffix in {".pem", ".key"}:
                result.fail(f"secret-like staged file present: {path}")
        tool = self.stage / "ops/direct-final-deployment.sh"
        if tool.is_file():
            digest = hashlib.sha256(tool.read_bytes()).hexdigest()
            result.values["staged_tool_sha"] = digest
            if digest != EXPECTED_TOOL_SHA:
                result.fail("staged deployment tool checksum mismatch")

    def _service_ids(self, service: str, *, all_containers: bool) -> tuple[list[str], str | None]:
        args = [
            "docker",
            "ps",
            "-aq" if all_containers else "-q",
            "--no-trunc",
            "--filter",
            f"label=com.docker.compose.project={PROJECT}",
            "--filter",
            f"label=com.docker.compose.service={service}",
        ]
        completed = self.run(args)
        if completed.returncode != 0:
            return [], completed.stderr.strip() or "docker inspection failed"
        return [line for line in completed.stdout.splitlines() if line], None

    def verify_runtime(self, result: Result) -> None:
        services: dict[str, list[str]] = {}
        for service in ("db", "redis", "api", "frontend", "celery-worker", "celery-beat"):
            ids, error = self._service_ids(service, all_containers=True)
            if error:
                result.fail(f"Docker inspection failed for {service}: {error}")
                continue
            services[service] = ids
            if service in {"celery-worker", "celery-beat"}:
                result.values[f"{service}_containers"] = str(len(ids))
                if len(ids) > 1:
                    result.fail(f"duplicate {service} containers")
                elif not ids:
                    result.fail(f"{service} container absent under the approved topology")
            elif len(ids) != 1:
                result.fail(f"expected one {service} container")
        for service in ("celery-worker", "celery-beat"):
            for container in services.get(service, [])[:1]:
                inspect = self.run(
                    [
                        "docker",
                        "inspect",
                        "-f",
                        "{{.State.Status}}|{{.RestartCount}}|{{.State.Pid}}|{{.Config.Image}}",
                        container,
                    ]
                )
                if inspect.returncode != 0:
                    result.fail(f"Docker inspection failed for {service} container")
                else:
                    result.values[f"{service}_lifecycle"] = inspect.stdout.strip()
                    lifecycle = inspect.stdout.strip().split("|", 1)[0]
                    if service == "celery-worker" and lifecycle != "running":
                        result.fail("approved closed topology requires a running Worker")
                    if service == "celery-beat" and lifecycle == "running":
                        result.fail("Beat must remain stopped while automation is closed")
                running = self.run(["docker", "ps", "-q", "--filter", f"id={container}"])
                if running.returncode != 0:
                    result.fail(f"running-state inspection failed for {service}")
                elif running.stdout.strip():
                    process = self.run(["docker", "top", container, "-eo", "pid,stat,comm"])
                    if process.returncode != 0:
                        result.fail(f"process inspection failed for {service}")
                    log = self.run(["docker", "logs", "--since", "30m", "--tail", "80", container])
                    if log.returncode == 0:
                        result.values[f"{service}_sanitized_log"] = "\n".join(
                            line
                            for line in log.stdout.splitlines()
                            if any(
                                word in line.lower()
                                for word in ("error", "fail", "heartbeat", "worker", "beat")
                            )
                        )[:4000]
                    if service == "celery-beat":
                        scheduler = self.run(
                            ["docker", "exec", container, "sh", "-ceu", "pgrep -fc 'celery.*beat'"]
                        )
                        if scheduler.returncode != 0:
                            result.fail("Beat scheduler inspection failed")
                        elif scheduler.stdout.strip() != "0":
                            result.fail(
                                "Beat must have zero active schedulers while automation is closed"
                            )
                elif service == "celery-beat":
                    result.values["scheduler_count"] = "0"
        result.values["scheduler_contract"] = (
            "exactly one stopped Beat container and zero running schedulers"
        )

    def verify_database_and_safety(self, result: Result) -> None:
        db_ids, db_error = self._service_ids("db", all_containers=False)
        api_ids, api_error = self._service_ids("api", all_containers=False)
        redis_ids, redis_error = self._service_ids("redis", all_containers=False)
        for service, error in (("db", db_error), ("api", api_error), ("redis", redis_error)):
            if error:
                result.fail(f"Docker inspection failed for {service}: {error}")
        if len(db_ids) != 1 or len(api_ids) != 1 or len(redis_ids) != 1:
            result.fail("database, API, and Redis must each have one running container")
            return
        db, api, redis = db_ids[0], api_ids[0], redis_ids[0]
        revision = self.run(
            [
                "docker",
                "exec",
                db,
                "sh",
                "-ceu",
                'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" '
                '-c "select version_num from public.alembic_version"',
            ]
        )
        if revision.returncode != 0 or revision.stdout.strip() != "027":
            result.fail(f"database revision is not 027: {revision.stdout.strip()}")
        else:
            result.values["database_revision"] = "027"
        env_result = self.run(
            ["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", api]
        )
        env: dict[str, str] = {}
        if env_result.returncode == 0:
            for line in env_result.stdout.splitlines():
                key, sep, value = line.partition("=")
                if sep:
                    env[key] = value
        else:
            result.fail("API environment inspection failed")
        expected = {
            "AUTOMATION_EXECUTION_ENABLED": "false",
            "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED": "false",
            "AUTOMATION_EMERGENCY_STOP": "true",
            "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED": "true",
            "AUTOMATION_AI_BUDGET_ENABLED": "true",
            "AI_MAX_ATTEMPTS": "1",
            "ALIEXPRESS_MAX_RETRIES": "0",
        }
        for key, value in expected.items():
            if env.get(key) != value:
                result.fail(f"closed configuration mismatch: {key}")
        redis_db = env.get("REDIS_DB") or "0"
        latch_key = env.get("AUTOMATION_REDIS_EXECUTION_LATCH_KEY") or LATCH_KEY
        result.values["redis_db"] = redis_db
        result.values["redis_latch_key"] = latch_key
        latch = self.run(
            ["docker", "exec", redis, "redis-cli", "--raw", "-n", redis_db, "EXISTS", latch_key]
        )
        if latch.returncode != 0 or latch.stdout.strip() != "0":
            result.fail("Redis latch is present or could not be inspected")

    def verify_backup(self, result: Result) -> None:
        checksum = self.backup.with_name(self.backup.name + ".sha256")
        if not self.backup.is_file() or not checksum.is_file():
            result.fail("verified local backup or checksum is missing")
            return
        check = self.run(["sha256sum", "-c", str(checksum)])
        if check.returncode != 0:
            result.fail("backup checksum verification failed")
            return
        db_ids, error = self._service_ids("db", all_containers=False)
        if error or len(db_ids) != 1:
            result.fail("cannot verify backup manifest: database inspection failed")
            return
        manifest = self.run(
            ["docker", "exec", "-i", db_ids[0], "pg_restore", "--list"],
            input_data=self.backup.read_bytes(),
        )
        if manifest.returncode != 0:
            result.fail("backup manifest verification failed")
            return
        result.values["backup"] = "verified"

    def verify_monitor(self, result: Result, *, deferred: bool = False) -> bool:
        fail = result.fail_monitoring if deferred else result.fail
        state = self.run(
            [
                "systemctl",
                "show",
                "affiliate-monitor.service",
                "-p",
                "ActiveState",
                "-p",
                "Result",
                "-p",
                "ExecMainStatus",
            ]
        )
        if state.returncode != 0:
            fail("monitor service inspection failed")
            return False
        result.values["monitor"] = state.stdout.strip()
        if "Result=success" not in state.stdout:
            fail("monitor service failure remains unresolved")
            return False
        return True

    def verify_rollback(self, result: Result) -> None:
        metadata = self.state / "rollback-images.tsv"
        if not metadata.is_file():
            result.fail("rollback image metadata is missing")
            return
        roles: dict[str, str] = {}
        for line in metadata.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2:
                roles[parts[0]] = parts[1]
        for role in ("api", "frontend"):
            image = roles.get(role)
            if not image:
                result.fail(f"rollback image missing for {role}")
                continue
            inspected = self.run(["docker", "image", "inspect", image])
            if inspected.returncode != 0:
                result.fail(f"rollback image unavailable for {role}")
            else:
                result.values[f"rollback_{role}"] = image

    def replace_tool(self, result: Result) -> bool:
        if result.failures:
            return False
        if self.tty_reader is None:
            with open("/dev/tty", encoding="utf-8") as tty:
                print("Type APPROVE TOOL REPLACEMENT to continue:", file=sys.stderr, flush=True)
                approval = tty.readline().strip()
        else:
            approval = self.tty_reader().strip()
        if approval != "APPROVE TOOL REPLACEMENT":
            result.fail("owner rejected tool replacement")
            return False
        if not self.tool.is_file():
            result.fail("installed deployment tool is missing")
            return False
        previous = self.state / "previous-final-deployment.sh"
        try:
            self.state.mkdir(parents=True, exist_ok=True)
            if previous.exists():
                previous = self.state / "previous-final-deployment.previous.sh"
            shutil.copy2(self.tool, previous)
            os.chmod(previous, 0o600)
            fd, temp_name = tempfile.mkstemp(
                prefix=".affiliate-final-deployment.", dir=str(self.tool.parent)
            )
            os.close(fd)
            temp = Path(temp_name)
            try:
                shutil.copyfile(self.stage / "ops/direct-final-deployment.sh", temp)
                os.chmod(temp, 0o700)
                digest = hashlib.sha256(temp.read_bytes()).hexdigest()
                if digest != EXPECTED_TOOL_SHA:
                    result.fail("temporary replacement checksum mismatch")
                    return False
                syntax = self.run(["bash", "-n", str(temp)])
                if syntax.returncode != 0:
                    result.fail("temporary replacement syntax validation failed")
                    return False
                os.replace(temp, self.tool)
            finally:
                temp.unlink(missing_ok=True)
            digest = hashlib.sha256(self.tool.read_bytes()).hexdigest()
            if digest != EXPECTED_TOOL_SHA or stat.S_IMODE(self.tool.stat().st_mode) != 0o700:
                result.fail("installed replacement verification failed")
                return False
            result.values["previous_tool"] = str(previous)
            result.values["tool_sha"] = digest
            return True
        except OSError as exc:
            result.fail(f"tool replacement failed safely: {exc}")
            return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--replace-tool", action="store_true")
    parser.add_argument("--monitoring-deferred", action="store_true")
    args = parser.parse_args()
    operation = Maintenance()
    result = Result()
    operation.verify_stage(result)
    operation.verify_runtime(result)
    operation.verify_database_and_safety(result)
    operation.verify_backup(result)
    operation.verify_monitor(result, deferred=args.monitoring_deferred)
    operation.verify_rollback(result)
    tool_pass = operation.replace_tool(result) if args.replace_tool else False
    print("OFFHOST_BACKUP=DEFERRED_BY_OWNER")
    print(f"TOOL_REPLACEMENT={'PASS' if tool_pass else 'NOT_PERFORMED'}")
    core_pass = tool_pass and not result.failures
    print(f"MP4B_CORE_READINESS={'PASS' if core_pass else 'BLOCKED'}")
    if args.monitoring_deferred:
        print("MP4B_MONITORING_STATUS=DEFERRED_BY_OWNER")
        for failure in result.monitoring_failures:
            print(f"MONITORING_FAILURE={failure}", file=sys.stderr)
        print("MP4B_READINESS=BLOCKED_MONITORING_DEFERRED")
    else:
        print(f"MP4B_MONITORING_STATUS={'PASS' if not result.monitoring_failures else 'BLOCKED'}")
        readiness = "PASS" if core_pass and not result.monitoring_failures else "BLOCKED"
        print(f"MP4B_READINESS={readiness}")
    for key, value in sorted(result.values.items()):
        print(f"{key.upper()}={value}")
    for failure in result.failures:
        print(f"FAILURE={failure}", file=sys.stderr)
    return 0 if tool_pass and not result.failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
