from ops.affiliate_monitor_contract import evaluate


def snapshot(**overrides):
    value = {
        "execution": "false",
        "workspace": "false",
        "emergency": "true",
        "latch": "0",
        "worker": "running",
        "worker_ping": "pass",
        "beat": "exited",
        "schedulers": "0",
        "heartbeat": "missing",
        "infrastructure": "pass",
        "frontend": "pass",
    }
    value.update(overrides)
    return value


def test_healthy_closed_state_accepts_missing_heartbeat():
    assert evaluate(snapshot()) == ("closed", [])


def test_closed_unhealthy_worker_fails():
    mode, failures = evaluate(snapshot(worker_ping="fail"))
    assert mode is None and any("ping" in failure for failure in failures)


def test_running_beat_fails_closed_contract():
    mode, failures = evaluate(snapshot(beat="running", schedulers="1"))
    assert mode is None and failures


def test_missing_closed_evidence_fails():
    mode, failures = evaluate(snapshot(latch=None))
    assert mode is None and failures


def test_latch_fails_closed_contract():
    mode, failures = evaluate(snapshot(latch="1"))
    assert mode is None and failures


def test_active_state_requires_fresh_heartbeat():
    mode, failures = evaluate(
        snapshot(
            execution="true", workspace="true", emergency="false",
            beat="running", schedulers="1", heartbeat="fresh",
        )
    )
    assert (mode, failures) == ("active", [])


def test_active_state_missing_heartbeat_fails():
    mode, failures = evaluate(
        snapshot(
            execution="true", workspace="true", emergency="false",
            beat="running", schedulers="1",
        )
    )
    assert mode is None and any("heartbeat" in failure for failure in failures)


def test_duplicate_scheduler_fails():
    mode, failures = evaluate(snapshot(schedulers="2"))
    assert mode is None and failures


def test_infrastructure_failure_fails():
    mode, failures = evaluate(snapshot(infrastructure="fail"))
    assert mode is None and failures


def test_frontend_failure_fails():
    mode, failures = evaluate(snapshot(frontend="fail"))
    assert mode is None and failures


def test_mixed_state_fails():
    mode, failures = evaluate(snapshot(execution="true"))
    assert mode is None and any("mixed" in failure for failure in failures)
