"""MVP idempotency-guard coverage for Telegram publish."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.enums import QueueStatus
from app.repositories.queue import QueuePublishAttemptRepository
from app.services.exceptions import ConflictError
from app.services.queue import TelegramPublishingService
from tests.factories.queue_publishing import create_attempt, create_publishable_queue_item


@pytest.mark.asyncio
async def test_second_publish_same_content_conflicts_without_new_attempt(
    session,
    mock_telegram_publisher_success,
):
    item = await create_publishable_queue_item(session, content="Idempotent content")
    service = TelegramPublishingService(session)

    await service.publish_queue_item(item.id)
    assert len(mock_telegram_publisher_success) == 1

    with pytest.raises(ConflictError):
        await service.publish_queue_item(item.id)

    assert len(mock_telegram_publisher_success) == 1
    attempts = await QueuePublishAttemptRepository(session).list_attempts(item.id)
    assert len(attempts) == 1
    assert attempts[0].status == "succeeded"


@pytest.mark.asyncio
async def test_content_edit_allows_fresh_publish_attempt(
    session,
    mock_telegram_publisher_success,
):
    item = await create_publishable_queue_item(session, content="Original content")
    service = TelegramPublishingService(session)

    await service.publish_queue_item(item.id)
    assert len(mock_telegram_publisher_success) == 1

    # Reset to a publishable status and change content so the guard sees a new hash.
    item.content = "Edited content for republish"
    item.status = QueueStatus.QUEUED
    item.published_at = None
    item.telegram_message_id = None
    await session.flush()

    response = await service.publish_queue_item(item.id)

    assert response.telegram_message_id == 123456789
    assert len(mock_telegram_publisher_success) == 2
    attempts = await QueuePublishAttemptRepository(session).list_attempts(item.id)
    assert len(attempts) == 2
    assert {a.status for a in attempts} == {"succeeded"}


@pytest.mark.asyncio
async def test_expired_started_telegram_attempt_reaches_provider_again(
    session,
    mock_telegram_publisher_success,
):
    """Document the residual duplicate-send risk after the guard window expires.

    The started row models a worker crash after the durable claim commit and
    before the provider call. Once its bounded guard expires, the current
    Telegram path permits a new attempt even though the original transport
    outcome is unresolved.
    """
    item = await create_publishable_queue_item(
        session,
        content="Ambiguous Telegram delivery",
    )
    service = TelegramPublishingService(session)
    snapshot = service._build_publish_snapshot(item)
    await create_attempt(
        session,
        item.id,
        content_hash=snapshot.content_hash,
        expires_at=datetime(2020, 1, 1, tzinfo=UTC),
        occurred_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    await session.commit()

    await service.publish_queue_item(item.id)

    assert len(mock_telegram_publisher_success) == 1
    attempts = await QueuePublishAttemptRepository(session).list_attempts(item.id)
    assert len(attempts) == 2
    assert attempts[0].status == "succeeded"
    assert attempts[1].status == "started"


@pytest.mark.asyncio
async def test_active_started_telegram_attempt_blocks_provider_submission(
    session,
    mock_telegram_publisher_success,
):
    """The existing bounded guard still suppresses an active unresolved attempt."""
    item = await create_publishable_queue_item(
        session,
        content="Active Telegram delivery",
    )
    service = TelegramPublishingService(session)
    snapshot = service._build_publish_snapshot(item)
    await create_attempt(
        session,
        item.id,
        content_hash=snapshot.content_hash,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    await session.commit()

    with pytest.raises(ConflictError, match="in progress"):
        await service.publish_queue_item(item.id)

    assert mock_telegram_publisher_success == []
    attempts = await QueuePublishAttemptRepository(session).list_attempts(item.id)
    assert len(attempts) == 1
    assert attempts[0].status == "started"
