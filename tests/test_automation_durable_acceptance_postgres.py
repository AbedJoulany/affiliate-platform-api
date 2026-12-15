"""Focused PostgreSQL acceptance coverage for durable automation recovery."""

from __future__ import annotations

import os
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.core.enums import BotPermissionStatus, ProductStatus, QueueStatus
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.product import Product
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace import Workspace
from app.schemas.queue import QueueCreate
from app.services.automation_evidence import affiliate_url_fingerprint
from app.services.exceptions import ConflictError
from app.services.queue import QueueService

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not POSTGRES_URL, reason="Requires isolated TEST_POSTGRES_URL"),
]


@pytest.fixture(scope="module")
def postgres_migrated():
    assert os.environ.get("DATABASE_URL") == POSTGRES_URL
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture
async def pg_session_factory(postgres_migrated):
    engine = create_async_engine(POSTGRES_URL, pool_size=3, max_overflow=3)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


async def test_cross_run_deduplication_obeys_exact_seven_day_boundary(
    pg_session_factory, monkeypatch
):
    """A successful run blocks the same product through the exact boundary."""

    frozen_now = datetime(2030, 1, 8, 12, 0, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen_now if tz is None else frozen_now.astimezone(tz)

    monkeypatch.setattr("app.services.queue.datetime", FrozenDateTime)
    affiliate_url = "https://affiliate.example/cross-run?ref=a%2Bb&order=two%26one"
    async with pg_session_factory() as session:
        workspace = Workspace(name=f"cross-run-{uuid4().hex}")
        session.add(workspace)
        await session.flush()
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=f"cross-run-{uuid4().hex}",
            title="Cross-run destination",
            bot_permission_status=BotPermissionStatus.GRANTED,
            can_post_messages=True,
            is_active=True,
        )
        product = Product(
            aliexpress_product_id=uuid4().hex,
            title="Cross-run product",
            price=Decimal("10.00"),
            image_url="https://example.test/image.png",
            product_url="https://example.test/product",
            affiliate_url=affiliate_url,
            status=ProductStatus.ACTIVE,
        )
        session.add_all([channel, product])
        await session.flush()
        policy = AutomationPolicy(workspace_id=workspace.id)
        session.add(policy)
        await session.flush()
        first_run = AutomationRun(
            workspace_id=workspace.id,
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=frozen_now.date() - timedelta(days=1),
            scheduled_for=frozen_now - timedelta(days=1),
            status="completed",
        )
        second_run = AutomationRun(
            workspace_id=workspace.id,
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=frozen_now.date(),
            scheduled_for=frozen_now,
            status="running",
        )
        session.add_all([first_run, second_run])
        await session.flush()
        first_item = AutomationRunItem(
            run_id=first_run.id,
            product_id=product.id,
            selection_rank=1,
            status="queued",
            generation_state="succeeded",
            affiliate_url_snapshot=affiliate_url,
            affiliate_url_fingerprint=affiliate_url_fingerprint(affiliate_url),
        )
        second_item = AutomationRunItem(
            run_id=second_run.id,
            product_id=product.id,
            selection_rank=1,
            status="generated",
            generation_state="succeeded",
            affiliate_url_snapshot=affiliate_url,
            affiliate_url_fingerprint=affiliate_url_fingerprint(affiliate_url),
        )
        session.add_all([first_item, second_item])
        await session.flush()
        first_queue = QueueItem(
            workspace_id=workspace.id,
            product_id=product.id,
            channel_id=channel.id,
            provider="telegram",
            content="First run",
            status=QueueStatus.PUBLISHED,
            button_url=affiliate_url,
            automation_owned=True,
            automation_run_item_id=first_item.id,
            affiliate_url_fingerprint=affiliate_url_fingerprint(affiliate_url),
            published_at=frozen_now - timedelta(days=7),
            telegram_message_id=1001,
        )
        session.add(first_queue)
        await session.flush()
        first_item.queue_item_id = first_queue.id
        first_item.queue_created_at = frozen_now - timedelta(days=7)
        session.add(
            QueuePublishAttempt(
                queue_id=first_queue.id,
                attempt_number=1,
                provider="telegram",
                status="succeeded",
                content_hash="a" * 64,
                idempotency_expires_at=frozen_now + timedelta(days=1),
                provider_chat_id=channel.telegram_channel_id,
                provider_message_id=1001,
                occurred_at=frozen_now - timedelta(days=7),
            )
        )
        await session.commit()
        workspace_id = workspace.id
        channel_id = channel.id
        product_id = product.id
        second_item_id = second_item.id
        first_queue_id = first_queue.id

        with pytest.raises(ConflictError, match="already reserved or recently published"):
            await QueueService(session).create_automation_scheduled(
                QueueCreate(
                    content="Second run at boundary",
                    status=QueueStatus.SCHEDULED,
                    scheduled_at=frozen_now + timedelta(days=1),
                    provider="telegram",
                    channel_id=channel_id,
                    product_id=product_id,
                    button_text="Buy",
                    button_url=affiliate_url,
                ),
                workspace_id,
                expected_affiliate_url=affiliate_url,
                timezone_name="UTC",
                preferred_time_local=time(12, 0),
                daily_limit=1,
                automation_run_item_id=second_item_id,
            )
        await session.rollback()

        await session.execute(
            QueuePublishAttempt.__table__.update()
            .where(QueuePublishAttempt.queue_id == first_queue_id)
            .values(occurred_at=frozen_now - timedelta(days=7, seconds=1))
        )
        await session.execute(
            QueueItem.__table__.update()
            .where(QueueItem.id == first_queue_id)
            .values(published_at=frozen_now - timedelta(days=7, seconds=1))
        )
        await session.commit()

        created = await QueueService(session).create_automation_scheduled(
            QueueCreate(
                content="Second run after window",
                status=QueueStatus.SCHEDULED,
                scheduled_at=frozen_now + timedelta(days=1),
                provider="telegram",
                channel_id=channel_id,
                product_id=product_id,
                button_text="Buy",
                button_url=affiliate_url,
            ),
            workspace_id,
            expected_affiliate_url=affiliate_url,
            timezone_name="UTC",
            preferred_time_local=time(12, 0),
            daily_limit=1,
            automation_run_item_id=second_item_id,
        )
        await session.commit()
        assert created.automation_run_item_id == second_item_id
