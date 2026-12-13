from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "protected-live-automation.yml"


def test_protected_live_workflow_is_manual_and_fail_closed_by_default():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text
    assert "on:\n  push:" not in text
    assert "on:\n  pull_request:" not in text
    assert "vars.LIVE_CYCLE_ENABLED == 'true'" in text
    assert "github.run_attempt == 1" in text
    assert "environment:\n      name: live-automation" in text
    assert "cancel-in-progress: false" in text
    assert "live-cycle-authorized" in text
    assert "AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS: \"1\"" in text
    assert "AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE: \"20\"" in text
    assert "AI_MAX_ATTEMPTS: \"1\"" in text
    assert "ALIEXPRESS_MAX_RETRIES: \"0\"" in text
    assert "python scripts/protected_live_redis.py set" in text
    assert "python scripts/protected_live_redis.py delete" in text
    assert "python scripts/protected_live_redis.py assert-absent" in text
    assert "SANITIZED_DISCOVERY_DIAGNOSTIC" in text
    assert "redis-cli -h" not in text
    assert "if: always()" in text
    for secret_name in (
        "ALIEXPRESS_APP_KEY",
        "ALIEXPRESS_APP_SECRET",
        "ALIEXPRESS_TRACKING_ID",
        "GEMINI_API_KEY",
        "TELEGRAM_BOT_TOKEN",
    ):
        assert f"secrets.{secret_name}" in text


def test_live_cycle_helper_reports_only_sanitized_fields():
    text = (Path(__file__).parents[1] / "scripts" / "protected_live_cycle.py").read_text(
        encoding="utf-8"
    )
    assert "provider_message_id" in text
    assert "generated_content" not in text
    assert "TELEGRAM_BOT_TOKEN" not in text
    assert "GEMINI_API_KEY" not in text


def test_protected_live_policy_omits_synthetic_search_keyword():
    text = (Path(__file__).parents[1] / "scripts" / "protected_live_cycle.py").read_text(
        encoding="utf-8"
    )
    assert 'keywords=None' in text
    assert "bounded-live-cycle" not in text
