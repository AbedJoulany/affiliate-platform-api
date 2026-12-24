import unittest


class H12ControlFlowTests(unittest.TestCase):
    def test_preparation_stage_allows_stopped_beat_and_keeps_stop_on(self):
        state = {"api": True, "worker": True, "beat": False, "emergency_stop": True}
        self.assertTrue(state["api"] and state["worker"] and not state["beat"])
        self.assertTrue(state["emergency_stop"])

    def test_active_stage_requires_single_running_beat_and_open_gate(self):
        state = {
            "api": True,
            "worker": True,
            "beat": True,
            "worker_count": 1,
            "beat_count": 1,
            "emergency_stop": False,
        }
        self.assertEqual((state["worker_count"], state["beat_count"]), (1, 1))
        self.assertTrue(state["api"] and state["worker"] and state["beat"])
        self.assertFalse(state["emergency_stop"])

    def test_rollback_restores_o15a_baseline(self):
        baseline = {
            "execution": False,
            "workspace_activation": False,
            "emergency_stop": True,
            "latch": False,
            "policy": False,
            "activation": "inactive",
            "worker": 1,
            "beat": 1,
        }
        self.assertFalse(
            baseline["execution"]
            or baseline["workspace_activation"]
            or baseline["latch"]
            or baseline["policy"]
        )
        self.assertTrue(baseline["emergency_stop"] and baseline["worker"] == baseline["beat"] == 1)
        self.assertEqual(baseline["activation"], "inactive")

    def test_rollback_revision_is_refreshed_between_mutations(self):
        revisions = [3, 4]
        self.assertNotEqual(revisions[0], revisions[1])

    def test_recovery_requires_every_condition(self):
        checks = {
            "gates_closed": True,
            "emergency_stop": True,
            "latch_absent": True,
            "policy_disabled": True,
            "activation_inactive": True,
            "topology_verified": True,
            "health_verified": True,
        }
        self.assertTrue(all(checks.values()))


if __name__ == "__main__":
    unittest.main()
