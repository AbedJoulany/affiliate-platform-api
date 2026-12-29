from datetime import UTC, datetime
from uuid import UUID

from redis import asyncio as redis

from app.core.config import get_settings
from app.core.database import get_async_session_maker
from app.events.deps import create_event_publisher
from app.repositories.queue import QueueRepository
from app.services.automation_execution_gate import (
    automation_execution_available,
    automation_execution_permitted,
)
from app.services.exceptions import TelegramPublishError
from app.services.queue import TelegramPublishingService
from app.worker.async_utils import run_async
from app.worker.celery_app import celery_app

settings = get_settings()


async def _process_publish_queue(
    batch_size: int | None = None,
    *,
    mark_transport_failure_terminal: bool = False,
) -> dict:
    limit = batch_size or settings.celery_publish_batch_size
    session_maker = get_async_session_maker()
    redis_client = redis.from_url(settings.broker_url)
    try:
        events = create_event_publisher(redis_client)
        async with session_maker() as session:
            service = TelegramPublishingService(session, events=events)
            scheduled_results = await service.publish_due_scheduled(
                limit=limit,
                mark_transport_failure_terminal=mark_transport_failure_terminal,
            )
            queued_results = await service.publish_queued_items(
                limit=limit,
                mark_transport_failure_terminal=mark_transport_failure_terminal,
            )
            await session.commit()
        return {
            "scheduled_published": len(scheduled_results),
            "queued_published": len(queued_results),
            "published_queue_ids": [
                str(result.queue_id)
                for result in (*scheduled_results, *queued_results)
            ],
        }
    finally:
        await redis_client.aclose()


async def _publish_single_queue_item(
    queue_id: UUID,
    *,
    mark_transport_failure_terminal: bool = False,
) -> dict:
    session_maker = get_async_session_maker()
    redis_client = redis.from_url(settings.broker_url)
    try:
        events = create_event_publisher(redis_client)
        async with session_maker() as session:
            service = TelegramPublishingService(session, events=events)
            result = await service.publish_queue_item(
                queue_id,
                mark_transport_failure_terminal=mark_transport_failure_terminal,
            )
            await session.commit()
        return result.model_dump(mode="json")
    finally:
        await redis_client.aclose()


async def _process_bounded_publish_queue(
    *, workspace_id: UUID, destination_id: UUID, batch_size: int | None = None
) -> dict:
    limit = batch_size or settings.celery_publish_batch_size
    session_maker = get_async_session_maker()
    redis_client = redis.from_url(settings.broker_url)
    try:
        events = create_event_publisher(redis_client)
        async with session_maker() as session:
            repo = QueueRepository(session)
            items = await repo.list_bounded_automation_items(
                workspace_id=workspace_id,
                destination_id=destination_id,
                due_before=datetime.now(UTC),
                limit=limit,
            )
            service = TelegramPublishingService(session, events=events)
            published = 0
            stopped = 0
            for item in items:
                try:
                    await service.publish_queue_item(
                        item.id,
                        mark_transport_failure_terminal=True,
                    )
                    published += 1
                except Exception:
                    await session.rollback()
                    stopped += 1
            return {"status": "bounded", "published": published, "stopped": stopped}
    finally:
        await redis_client.aclose()


def _is_final_celery_attempt(task) -> bool:
    """True when Celery will not schedule another autoretry after this failure."""
    max_retries = task.max_retries
    if max_retries is None:
        return False
    return int(task.request.retries) >= int(max_retries)


async def _scheduler_execution_permitted() -> bool:
    return automation_execution_available() and await automation_execution_permitted(True)


# Standard Queue publishing retains its historical Celery retry semantics:
# max_retries=3 means one initial task execution plus up to three retries.
# Bounded automation uses the scoped path below and catches each item outcome,
# so a provider failure cannot create an additional Celery submission.
#
# Duplicate-send protection: Celery autoretry re-enters
# TelegramPublishingService.publish_queue_item, which applies the shared
# claim/idempotency guard (row lock + active_guard_lookup) before contacting
# Telegram. An unexpired started/succeeded attempt for the same content hash
# suppresses the retry without creating a new attempt row.
#
# Dead-letter marking (Task 8): on the final Celery execution, transport failures
# are persisted as attempt error_code=dead_letter. QueueItem.status is unchanged.
@celery_app.task(
    bind=True,
    name="app.worker.tasks.publishing.process_publish_queue",
    autoretry_for=() if settings.automation_bounded_mode_enabled else (TelegramPublishError,),
    max_retries=0 if settings.automation_bounded_mode_enabled else 3,
    retry_backoff=True,
    retry_jitter=True,
)
def process_publish_queue(self, batch_size: int | None = None) -> dict:
    current = get_settings()
    if getattr(current, "automation_pilot_mode_enabled", False):
        return {"status": "disabled_scheduler_separation"}
    if current.automation_bounded_mode_enabled:
        bounded = current
        if (
            not getattr(bounded, "automation_bounded_workspace_id", None)
            or not getattr(bounded, "automation_bounded_destination_id", None)
        ):
            return {"status": "disabled_bounded_mode"}
        return run_async(
            _process_bounded_publish_queue(
                workspace_id=bounded.automation_bounded_workspace_id,
                destination_id=bounded.automation_bounded_destination_id,
                batch_size=batch_size,
            )
        )
    if not run_async(_scheduler_execution_permitted()):
        return {"status": "disabled_execution_gate"}
    return run_async(
        _process_publish_queue(
            batch_size,
            mark_transport_failure_terminal=_is_final_celery_attempt(self),
        )
    )


@celery_app.task(
    bind=True,
    name="app.worker.tasks.publishing.publish_queue_item",
    autoretry_for=() if settings.automation_bounded_mode_enabled else (TelegramPublishError,),
    max_retries=0 if settings.automation_bounded_mode_enabled else 3,
    retry_backoff=True,
    retry_jitter=True,
)
def publish_queue_item_task(self, queue_id: str) -> dict:
    current = get_settings()
    if current.automation_bounded_mode_enabled:
        return {"status": "disabled_bounded_mode"}
    if getattr(current, "automation_pilot_mode_enabled", False):
        return {"status": "disabled_scheduler_separation"}
    if not run_async(_scheduler_execution_permitted()):
        return {"status": "disabled_execution_gate"}
    return run_async(
        _publish_single_queue_item(
            UUID(queue_id),
            mark_transport_failure_terminal=_is_final_celery_attempt(self),
        )
    )
