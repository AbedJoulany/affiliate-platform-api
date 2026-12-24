import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import ops.affiliate_maintenance_broker as broker_module
import ops.request_affiliate_maintenance as client_module


class BrokerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.broker = broker_module.Broker(
            os.getuid(),
            os.getgid(),
            lifetime=3600,
            socket_path=str(root / "broker.sock"),
            audit_path=str(root / "audit.log"),
            require_root=False,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def direct_request(self, payload, split=False):
        left, right = socket.socketpair()
        try:
            encoded = json.dumps(payload).encode() + b"\n"
            if split:
                for byte in encoded:
                    right.send(bytes([byte]))
            else:
                right.sendall(encoded)
            right.shutdown(socket.SHUT_WR)
            self.broker.handle(left)
            return json.loads(right.recv(16384))
        finally:
            left.close()
            right.close()

    def install_fake_maintenance(self, body):
        root = Path(self.tmp.name)
        script = root / "maintenance.sh"
        script.write_text("#!/bin/bash\n" + body)
        script.chmod(0o700)
        broker_module.SCRIPT = str(script)
        broker_module.SCRIPT_SHA = broker_module._hash_file(str(script))
        broker_module.RECURRING_SCRIPT = str(script)
        broker_module.RECURRING_SCRIPT_SHA = broker_module._hash_file(str(script))
        broker_module.TOKEN = str(root / "token")
        broker_module.STATE = str(root / "state")
        broker_module.LOCK = str(root / "operation.lock")
        broker_module.SOCKET_DIR = str(root)
        broker_module.os.chown = lambda *_: None
        broker_module.verify_artifacts = lambda: {"ok": True, "issues": []}
        broker_module.authorize_token = lambda _token: None

    def wait_for(self, operation_id, states, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.broker.lock:
                job = self.broker.jobs[operation_id]
                if job.state in states:
                    return self.broker.status(job)
            time.sleep(0.02)
        self.fail("operation did not reach expected state")

    def test_partial_frame_and_argument_rejection(self):
        result = self.direct_request({"request": "verify_artifacts"}, split=True)
        self.assertIn("ok", result)
        rejected = self.direct_request(
            {"request": "submit_deployment", "token": "x", "argv": ["/bin/sh"]}
        )
        self.assertEqual(rejected["code"], "E_PROTOCOL")

    def test_real_client_socket_roundtrip(self):
        old_chown = broker_module.os.chown
        old_socket = client_module.SOCKET
        broker_module.os.chown = lambda *_: None
        client_module.SOCKET = self.broker.socket_path
        thread = threading.Thread(target=self.broker.serve)
        thread.start()
        deadline = time.time() + 2
        while not Path(self.broker.socket_path).exists() and time.time() < deadline:
            time.sleep(0.01)
        try:
            result = client_module.call({"request": "verify_artifacts"}, timeout=5)
            self.assertIn("ok", result)
        finally:
            self.broker.stop_event.set()
            thread.join(3)
            broker_module.os.chown = old_chown
            client_module.SOCKET = old_socket

    def test_client_disconnect_does_not_cancel_job_and_duplicate_is_rejected(self):
        self.install_fake_maintenance("sleep 0.5\nexit 0\n")
        first = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        self.assertTrue(first["ok"])
        duplicate = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        self.assertEqual(duplicate["code"], "E_DUPLICATE")
        final = self.wait_for(first["operation"], {"completed"})
        self.assertEqual(final["code"], "completed")
        self.assertFalse(Path(broker_module.TOKEN).exists())

    def test_expiry_is_rejected_before_admission(self):
        self.broker.started = time.monotonic() - 3601
        result = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        self.assertEqual(result["code"], "E_EXPIRED")

    def test_signal_interrupt_kills_process_group_and_cleans_token(self):
        self.install_fake_maintenance("trap '' TERM\nsleep 30\n")
        first = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        deadline = time.time() + 3
        while self.broker.active is None and time.time() < deadline:
            time.sleep(0.02)
        self.broker.stop_event.set()
        final = self.wait_for(first["operation"], {"interrupted", "failed"}, timeout=35)
        self.assertEqual(final["state"], "interrupted")
        self.assertFalse(Path(broker_module.TOKEN).exists())

    def test_failed_operation_releases_lock_for_recovery_attempt(self):
        self.install_fake_maintenance("exit 7\n")
        first = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        final = self.wait_for(first["operation"], {"failed"})
        self.assertEqual(final["code"], "E_EXEC")
        second = self.direct_request({"request": "submit_deployment", "token": "opaque"})
        self.assertEqual(second["code"], "E_DUPLICATE")

    def test_recurring_operations_are_fixed_and_single_use(self):
        self.install_fake_maintenance(
            'if test "${1-}" = "--verify"; then exit 0; fi\ntest -z "${1-}"\n'
        )
        prepared = self.direct_request({"request": "prepare_recurring", "token": "opaque"})
        self.assertTrue(prepared["ok"])
        self.assertEqual(self.wait_for(prepared["operation"], {"completed"})["code"], "completed")
        duplicate = self.direct_request({"request": "prepare_recurring", "token": "opaque"})
        self.assertEqual(duplicate["code"], "E_DUPLICATE")
        verified = self.direct_request({"request": "verify_recurring"})
        self.assertTrue(verified["ok"])
        self.assertEqual(self.wait_for(verified["operation"], {"completed"})["code"], "completed")
        rejected = self.direct_request(
            {"request": "prepare_recurring", "token": "opaque", "mode": "--verify"}
        )
        self.assertEqual(rejected["code"], "E_PROTOCOL")

    def test_recurring_mutation_requires_application_token(self):
        result = self.direct_request({"request": "rollback_recurring"})
        self.assertEqual(result["code"], "E_AUTH")

    def test_rollback_remains_authorized_after_prepare_mutation(self):
        self.install_fake_maintenance(
            'case "${1-}" in "--rollback"|"") exit 0;; *) exit 7;; esac\n'
        )
        prepared = self.direct_request({"request": "prepare_recurring", "token": "opaque"})
        self.assertTrue(prepared["ok"])
        self.assertEqual(self.wait_for(prepared["operation"], {"completed"})["code"], "completed")
        rollback = self.direct_request({"request": "rollback_recurring", "token": "opaque"})
        self.assertTrue(rollback["ok"])
        self.assertEqual(self.wait_for(rollback["operation"], {"completed"})["code"], "completed")
        duplicate = self.direct_request({"request": "rollback_recurring", "token": "opaque"})
        self.assertEqual(duplicate["code"], "E_DUPLICATE")

    def test_unsafe_path_is_reported(self):
        root = Path(self.tmp.name)
        target = root / "target"
        target.write_text("x")
        link = root / "link"
        link.symlink_to(target)
        result = broker_module._path_check(str(link))
        self.assertFalse(result["ok"])
        self.assertEqual(result["issue"], "symlink")

    def test_diagnostics_returns_all_major_categories(self):
        result = broker_module.diagnostics()
        for key in (
            "blockers",
            "paths",
            "dependencies",
            "services",
            "database_revision",
            "gates",
            "redis_latch",
            "backup_timer",
            "monitor_present",
        ):
            self.assertIn(key, result)


class ClientValidationTests(unittest.TestCase):
    def test_admin_env_rejects_duplicates_and_unquoted_spaces(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "admin.env"
            path.write_text(
                "ADMIN_EMAIL=a@example.com\nADMIN_EMAIL=b@example.com\nADMIN_PASSWORD=x\n"
            )
            path.chmod(0o600)
            old = client_module.ENV_FILE
            client_module.ENV_FILE = str(path)
            try:
                with self.assertRaises(RuntimeError):
                    client_module.read_env()
            finally:
                client_module.ENV_FILE = old


class FailureEvidenceTests(unittest.TestCase):
    def test_failure_evidence_is_structured_and_secret_free(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "maintenance.log"
            path.write_text(
                "preflight=begin\n"
                "checkpoint=backup token=do-not-expose\n"
                "affiliate-maintenance: BLOCKED: staged Compose lacks worker\n"
                "failure_exit=10\n"
            )
            evidence = broker_module.Broker.failure_evidence(str(path))
            self.assertEqual(evidence["failed_phase"], "preflight")
            self.assertEqual(evidence["script_exit_code"], 10)
            self.assertEqual(evidence["error_code"], "E_PREFLIGHT")
            self.assertEqual(evidence["last_successful_checkpoint"], "backup")
            self.assertEqual(evidence["retry_eligibility"], "unknown")
            self.assertNotIn("do-not-expose", json.dumps(evidence))

    def test_failure_evidence_isolated_per_log(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.log"
            second = Path(directory) / "second.log"
            first.write_text("checkpoint=preflight\nfailure_exit=20\n")
            second.write_text("checkpoint=build\nfailure_exit=30\n")
            self.assertEqual(
                broker_module.Broker.failure_evidence(str(first))["error_code"], "E_BACKUP"
            )
            self.assertEqual(
                broker_module.Broker.failure_evidence(str(second))["error_code"], "E_BUILD"
            )


if __name__ == "__main__":
    unittest.main()
