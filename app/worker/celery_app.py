from celery import Celery
from celery.signals import worker_process_shutdown

from app.core.config import get_settings
from app.worker.async_utils import close_async_runner

settings = get_settings()

celery_app = Celery(
    "affiliate_platform",
    broker=settings.broker_url,
    backend=settings.result_backend_url,
    include=[
        "app.worker.tasks.publishing",
        "app.worker.tasks.discovery",
        "app.worker.tasks.health",
        "app.worker.tasks.automation",
    ],
)

_standard_beat_schedule = {
    "process-publish-queue": {
        "task": "app.worker.tasks.publishing.process_publish_queue",
        "schedule": float(settings.celery_publish_interval_seconds),
    },
    "refresh-hot-products": {
        "task": "app.worker.tasks.discovery.refresh_hot_products",
        "schedule": float(settings.celery_discovery_hot_interval_seconds),
    },
    "refresh-trending-products": {
        "task": "app.worker.tasks.discovery.refresh_trending_products",
        "schedule": float(settings.celery_discovery_trending_interval_seconds),
    },
    "refresh-aliexpress-categories": {
        "task": "app.worker.tasks.discovery.refresh_categories",
        "schedule": float(settings.celery_discovery_categories_interval_seconds),
    },
    "worker-heartbeat": {
        "task": "app.worker.tasks.health.worker_heartbeat",
        "schedule": float(settings.celery_heartbeat_interval_seconds),
    },
    "dispatch-due-automations": {
        "task": "app.worker.tasks.automation.dispatch_due_automations",
        "schedule": float(settings.celery_automation_dispatch_interval_seconds),
    },
}

_bounded_beat_schedule = {
    "worker-heartbeat": _standard_beat_schedule["worker-heartbeat"],
    "dispatch-due-automations": _standard_beat_schedule["dispatch-due-automations"],
}


def build_beat_schedule(settings):
    """Keep Beat continuously alive without exposing provider fan-out paths.

    Pilot mode is dispatched only by the scoped orchestration task. Discovery
    refresh and generic queue publishing are intentionally absent from its
    schedule; Beat remains a single scheduler for heartbeat and dispatch.
    """
    return (
        _bounded_beat_schedule
        if settings.automation_bounded_mode_enabled
        or getattr(settings, "automation_pilot_mode_enabled", False)
        else _standard_beat_schedule
    )

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    # Required for Flower (Phase B Task 3) to receive task success/failure events.
    # Does not change task schedules, retries, or business logic.
    worker_send_task_events=True,
    task_send_sent_event=True,
    worker_prefetch_multiplier=1,
    beat_schedule=build_beat_schedule(settings),
)


@worker_process_shutdown.connect
def _close_worker_async_resources(**_kwargs) -> None:
    close_async_runner()
