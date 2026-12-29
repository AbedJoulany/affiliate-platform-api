from pathlib import Path

from ops.affiliate_monitor_contract import evaluate


def test_worker_probe_resolves_contract_by_protected_absolute_path():
    source = (
        Path(__file__).parents[1] / "ops" / "affiliate-monitor-worker-probe.py"
    ).read_text()
    expected = (
        'runpy.run_path(\n'
        '    "/usr/local/lib/affiliate-monitor/affiliate_monitor_contract.py"'
    )
    assert expected in source
    assert "from affiliate_monitor_contract import evaluate" not in source


def test_worker_status_uses_persistent_systemd_runtime_directory():
    root = Path(__file__).parents[1] / "ops"
    service = (root / "affiliate-monitor-worker.service").read_text()
    probe = (root / "affiliate-monitor-worker-probe.py").read_text()
    wrapper = (root / "affiliate-monitor-closed-aware.py").read_text()
    assert "RuntimeDirectory=affiliate-monitor-worker" in service
    assert "RuntimeDirectoryPreserve=yes" in service
    expected = "/run/affiliate-monitor-worker/worker.status"
    assert f'STATE = Path("{expected}")' in probe
    assert f'STATE = Path("{expected}")' in wrapper
    assert 'monitor["check"].__globals__["http_ok"] = http_ok' in wrapper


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
