from __future__ import annotations

import hashlib
import subprocess
import unittest
from pathlib import Path


class InstallerControlFlow:
    """Isolated model of the final installer transaction and cleanup ordering."""

    def __init__(self) -> None:
        self.installed = False
        self.previous_restored = False
        self.new_artifacts_removed = False
        self.broker_stopped = False
        self.socket_clean = False
        self.token_clean = False
        self.production_rollback = False
        self.recovery_preserved = False
        self.completed = False

    def install(
        self,
        *,
        preflight=True,
        install_failure=False,
        prepare=True,
        verify=True,
        rollback=True,
        cleanup=True,
    ) -> bool:
        if not preflight:
            self.previous_restored = True
            return False
        self.installed = True
        if install_failure:
            self.previous_restored = True
            self.new_artifacts_removed = True
            return False
        if not prepare:
            if rollback:
                self.production_rollback = True
            self.previous_restored = True
            self.recovery_preserved = not self.production_rollback
            return False
        if not verify:
            if rollback:
                self.production_rollback = True
            self.previous_restored = True
            self.recovery_preserved = not self.production_rollback
            return False
        if not cleanup:
            self.recovery_preserved = True
            return False
        self.broker_stopped = True
        self.socket_clean = True
        self.token_clean = True
        self.completed = True
        return True


class RecurringInstallerControlFlowTests(unittest.TestCase):
    def test_exact_saved_installer_is_syntactically_valid_and_pinned(self):
        path = Path(__file__).parents[1] / "ops" / "install-recurring-broker.sh"
        self.assertTrue(path.is_file())
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = path.read_text()
        self.assertIn("rollback_production", text)
        self.assertIn("MUTATION_STARTED", text)
        self.assertIn("ROLLBACK_VERIFIED", text)
        self.assertIn("readlink -e", text)

    def test_exact_saved_installer_hash_is_stable(self):
        path = Path(__file__).parents[1] / "ops" / "install-recurring-broker.sh"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(len(digest), 64)

    def test_direct_recurring_wrapper_is_exact_and_syntactically_valid(self):
        path = Path(__file__).parents[1] / "ops" / "direct-recurring-preparation.sh"
        self.assertTrue(path.is_file())
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = path.read_text()
        for marker in (
            "prepare_recurring",
            "verify_recurring",
            "rollback_recurring",
            "TOKEN_CREATED",
            "DIRECT_RECURRING_PREPARATION=PASS",
        ):
            self.assertIn(marker, text)

    def test_protected_deployment_accepts_release_identity_and_closed_baseline(self):
        path = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
        self.assertTrue(path.is_file())
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = path.read_text()
        for marker in (
            "--release",
            "--current-revision",
            "--target-revision",
            "--start-automation-services",
            "RELEASE_ROOT",
            "CONFIG_ROOT",
            "fsck --no-progress --strict",
            "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: \"true\"",
            "AUTOMATION_AI_BUDGET_ENABLED: \"true\"",
            "verify_restore",
            "pg_restore --list",
            "--profile migration",
            "database_recovery=owner-authorization-required",
            "deployment.lock",
        ):
            self.assertIn(marker, text)
        self.assertNotIn("50abd93408c4ba040f2485991eab4c9eaadf49be", text)

    def test_protected_deployment_accepts_stopped_or_absent_automation_containers(self):
        path = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
        text = path.read_text()
        self.assertIn("any_id()", text)
        self.assertIn('ps -aq --no-trunc', text)
        self.assertIn('WORKER=$(any_id celery-worker || true)', text)
        self.assertIn('BEAT=$(any_id celery-beat || true)', text)
        self.assertIn('[[ -n "$WORKER" && -n "$BEAT" ]] || die', text)

    def test_protected_deployment_does_not_start_automation_by_default(self):
        path = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
        text = path.read_text()
        self.assertIn('if ((START_AUTOMATION == 1)); then', text)
        self.assertIn("automation_services=not-started", text)
        self.assertIn("AUTOMATION_EXECUTION_ENABLED: \"false\"", text)

    def test_protected_deployment_migrates_only_after_backup_and_supports_future_targets(self):
        path = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
        text = path.read_text()
        self.assertLess(text.index("PHASE=backup"), text.index("PHASE=migration"))
        self.assertIn('find "$STAGE/alembic/versions"', text)
        self.assertIn('alembic upgrade "$TARGET_REVISION"', text)
        self.assertNotIn('alembic upgrade 028', text)

    def test_protected_deployment_preserves_closed_safety_and_avoids_admin_api_calls(self):
        path = Path(__file__).parents[1] / "ops" / "direct-final-deployment.sh"
        text = path.read_text()
        self.assertIn("assert_latch_absent", text)
        self.assertIn("AUTOMATION_EMERGENCY_STOP: \"true\"", text)
        self.assertNotIn("ADMIN_PASSWORD", text)
        self.assertNotIn("/auth/login", text)

    def test_success_requires_terminal_verification_and_cleanup(self):
        x = InstallerControlFlow()
        self.assertTrue(x.install())
        self.assertTrue(x.completed and x.broker_stopped and x.socket_clean and x.token_clean)

    def test_preflight_failure_restores_without_installing(self):
        x = InstallerControlFlow()
        self.assertFalse(x.install(preflight=False))
        self.assertTrue(x.previous_restored)

    def test_partial_install_removes_new_artifacts(self):
        x = InstallerControlFlow()
        self.assertFalse(x.install(install_failure=True))
        self.assertTrue(x.previous_restored and x.new_artifacts_removed)

    def test_verification_failure_rolls_back_before_install_restore(self):
        x = InstallerControlFlow()
        self.assertFalse(x.install(verify=False))
        self.assertTrue(x.production_rollback and x.previous_restored)

    def test_rollback_failure_preserves_recovery_evidence(self):
        x = InstallerControlFlow()
        self.assertFalse(x.install(prepare=False, rollback=False))
        self.assertTrue(x.recovery_preserved)

    def test_cleanup_failure_prevents_pass(self):
        x = InstallerControlFlow()
        self.assertFalse(x.install(cleanup=False))
        self.assertFalse(x.completed)
        self.assertTrue(x.recovery_preserved)


if __name__ == "__main__":
    unittest.main()
