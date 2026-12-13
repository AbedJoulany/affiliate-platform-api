from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from app.core.config import Settings
from app.worker.celery_app import build_beat_schedule
from app.worker.tasks import discovery, publishing


def test_bounded_schedule_excludes_global_refresh_and_publish_tasks():
    settings = SimpleNamespace(automation_bounded_mode_enabled=True)
    schedule = build_beat_schedule(settings)

    assert set(schedule) == {"worker-heartbeat", "dispatch-due-automations"}


def test_standard_schedule_remains_unchanged_when_bounded_mode_is_disabled():
    settings = SimpleNamespace(automation_bounded_mode_enabled=False)
    schedule = build_beat_schedule(settings)

    assert "process-publish-queue" in schedule
    assert "refresh-hot-products" in schedule
    assert "refresh-trending-products" in schedule
    assert "refresh-aliexpress-categories" in schedule


def test_bounded_configuration_is_one_request_and_fail_closed_by_default():
    settings = Settings(
        automation_bounded_mode_enabled=True,
        automation_bounded_workspace_id=uuid4(),
        automation_bounded_destination_id=uuid4(),
        automation_bounded_cycle_date=date(2026, 12, 12),
    )

    assert settings.automation_bounded_discovery_max_requests == 1
    assert settings.automation_bounded_discovery_page_size == 20
    assert settings.automation_bounded_execution_timeout_seconds == 900
    assert settings.automation_execution_enabled is False
    assert settings.automation_emergency_stop is True


def test_bounded_worker_guards_suppress_stale_refresh_and_publish_messages(monkeypatch):
    bounded = SimpleNamespace(automation_bounded_mode_enabled=True)
    monkeypatch.setattr(discovery, "get_settings", lambda: bounded)
    monkeypatch.setattr(publishing, "get_settings", lambda: bounded)

    assert discovery.refresh_hot_products.run() == {"status": "disabled_bounded_mode"}
    assert discovery.refresh_trending_products.run() == {"status": "disabled_bounded_mode"}
    assert discovery.refresh_categories.run() == {"status": "disabled_bounded_mode"}
    assert publishing.process_publish_queue.run() == {"status": "disabled_bounded_mode"}
    assert publishing.publish_queue_item_task.run(str(uuid4())) == {
        "status": "disabled_bounded_mode"
    }
