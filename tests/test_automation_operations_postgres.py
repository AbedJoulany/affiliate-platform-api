"""PostgreSQL coverage for Phase 9B.5.1 operational read isolation/accounting."""

from __future__ import annotations

import os
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.auth.models import User
from app.auth.security import hash_password
from app.core.enums import (
    BotPermissionStatus,
    ProductStatus,
    QueueStatus,
    UserRole,
    WorkspaceMembershipRole,
)
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.product import Product
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.workspace_settings import WorkspaceSettings
from app.schemas.automation_content import (
    AutomationContentPreviewResponse,
    AutomationContentProductResult,
)
from app.schemas.automation_operations import AutomationReservationQuery, AutomationRunQuery
from app.schemas.automation_queue import AutomationQueuePrepareRequest
from app.services.automation_discovery import AutomationDiscoveryService
from app.services.automation_operations import AutomationOperationsService
from app.services.automation_queue import AutomationQueueService
from app.services.dashboard import DashboardService
from app.services.exceptions import NotFoundError

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not POSTGRES_URL, reason="Requires isolated TEST_POSTGRES_URL"),
]


@pytest.fixture(scope="module")
def postgres_migrated():
    if not POSTGRES_URL:
        pytest.skip("Requires isolated PostgreSQL")
    assert os.environ.get("DATABASE_URL") == POSTGRES_URL
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture
async def pg_session_factory(postgres_migrated):
    engine = create_async_engine(POSTGRES_URL, pool_size=4, max_overflow=4)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


async def _seed_workspace(session_factory, label: str, *, now: datetime | None = None):
    seed_now = now or datetime.now(UTC)
    async with session_factory() as session:
        user = User(
            email=f"phase951-{label}-{uuid4().hex}@example.com",
            hashed_password=hash_password("test-password-123"),
            full_name=f"Phase 9B.5.1 {label}",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"Phase 9B.5.1 {label}")
        session.add_all([user, workspace])
        await session.flush()
        session.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role=WorkspaceMembershipRole.OWNER,
            )
        )
        session.add(WorkspaceSettings(workspace_id=workspace.id, timezone="America/Los_Angeles"))
        policy = AutomationPolicy(workspace_id=workspace.id)
        session.add(policy)
        await session.flush()
        run = AutomationRun(
            workspace_id=workspace.id,
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=seed_now.date(),
            scheduled_for=seed_now,
            status="completed_with_errors",
            selected_count=4,
        )
        session.add(run)
        await session.flush()
        states = (
            ("reserved", 10, None),
            ("submitted", 20, None),
            ("settled", 50, 7),
            ("uncertain", 30, 500),
        )
        for rank, (state, reserved, actual_total) in enumerate(states, start=1):
            item = AutomationRunItem(
                run_id=run.id,
                selection_rank=rank,
                status="failed",
                generation_state="failed",
                failure_category="test_failure",
            )
            session.add(item)
            await session.flush()
            session.add(
                AutomationAIUsageReservation(
                    workspace_id=workspace.id,
                    run_id=run.id,
                    run_item_id=item.id,
                    provider_submission_id=uuid4(),
                    provider="openai",
                    requested_model="test-model",
                    workspace_usage_date=seed_now.astimezone(
                        ZoneInfo("America/Los_Angeles")
                    ).date(),
                    global_usage_date=seed_now.astimezone(UTC).date(),
                    status=state,
                    reserved_tokens=reserved,
                    actual_input_tokens=1 if actual_total is not None else None,
                    actual_output_tokens=actual_total - 1 if actual_total is not None else None,
                    actual_total_tokens=actual_total,
                    usage_complete=state == "settled",
                )
            )
        await session.commit()
        return user, workspace.id, run.id


async def test_postgres_operations_are_workspace_scoped_and_bounded(pg_session_factory):
    owner_a, workspace_a, run_id = await _seed_workspace(pg_session_factory, "a")
    _, _, run_id_b = await _seed_workspace(pg_session_factory, "b")
    async with pg_session_factory() as session:
        service = AutomationOperationsService(session)
        runs = await service.list_runs(owner_a, workspace_a, AutomationRunQuery(page_size=1))
        assert runs.total == 1
        assert len(runs.items) == 1
        assert runs.items[0].id == run_id

        reservations = await service.list_reservations(
            owner_a,
            workspace_a,
            AutomationReservationQuery(page_size=2, status="uncertain"),
        )
        assert reservations.total == 1
        assert reservations.items[0].workspace_id == workspace_a
        with pytest.raises(NotFoundError):
            await service.get_run(owner_a, workspace_a, run_id_b)


async def test_postgres_budget_summary_matches_enforcement_accounting(
    pg_session_factory, monkeypatch
):
    frozen_now = datetime(2026, 12, 4, 7, 46, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen_now if tz is None else frozen_now.astimezone(tz)

    monkeypatch.setattr("app.services.automation_operations.datetime", FrozenDateTime)
    owner, workspace_id, _ = await _seed_workspace(
        pg_session_factory, "summary", now=frozen_now
    )
    async with pg_session_factory() as session:
        summary = await AutomationOperationsService(session).budget_summary(owner, workspace_id)
        assert summary.accounted.requests == 4
        assert summary.accounted.tokens == 537
        assert summary.settled.tokens == 7
        assert summary.uncertain.tokens == 500
        assert summary.released.requests == 0
        assert summary.remaining_workspace_requests is None


async def test_postgres_reads_do_not_mutate_reservations(pg_session_factory):
    owner, workspace_id, _ = await _seed_workspace(pg_session_factory, "readonly")
    async with pg_session_factory() as session:
        before = await session.scalar(
            select(func.count(AutomationAIUsageReservation.id)).where(
                AutomationAIUsageReservation.workspace_id == workspace_id
            )
        )
        await AutomationOperationsService(session).list_reservations(
            owner, workspace_id, AutomationReservationQuery()
        )
        after = await session.scalar(
            select(func.count(AutomationAIUsageReservation.id)).where(
                AutomationAIUsageReservation.workspace_id == workspace_id
            )
        )
        assert before == after


async def test_postgres_dashboard_observability_is_scoped_and_read_only(
    pg_session_factory, monkeypatch
):
    frozen_now = datetime(2026, 12, 4, 7, 46, tzinfo=UTC)
    _, workspace_id, run_id = await _seed_workspace(
        pg_session_factory, "dashboard", now=frozen_now
    )
    monkeypatch.setattr(
        "app.repositories.dashboard.get_settings",
        lambda: type(
            "Settings",
            (),
            {
                "automation_ai_budget_enabled": True,
                "automation_ai_workspace_daily_request_limit": 10,
                "automation_ai_global_daily_request_limit": 20,
                "automation_ai_workspace_daily_token_limit": 2_000,
                "automation_ai_global_daily_token_limit": 4_000,
                "automation_ai_max_output_tokens": 100,
            },
        )(),
    )
    async with pg_session_factory() as session:
        run = await session.get(AutomationRun, run_id)
        run.status = "running"
        run.started_at = frozen_now - datetime.resolution
        run.lease_expires_at = frozen_now
        run_item = await session.scalar(
            select(AutomationRunItem).where(AutomationRunItem.run_id == run_id)
        )
        queue_item = QueueItem(
            workspace_id=workspace_id,
            title="Dashboard Telegram item",
            content="synthetic content",
            provider="telegram",
            status=QueueStatus.FAILED,
        )
        session.add(queue_item)
        await session.flush()
        run_item.queue_item_id = queue_item.id
        session.add(
            QueuePublishAttempt(
                queue_id=queue_item.id,
                attempt_number=1,
                provider="telegram",
                status="started",
                content_hash="a" * 64,
                idempotency_expires_at=frozen_now - datetime.resolution,
                occurred_at=frozen_now - datetime.resolution,
            )
        )
        await session.commit()
        before = await session.scalar(
            select(func.count(QueuePublishAttempt.id)).where(
                QueuePublishAttempt.queue_id == queue_item.id
            )
        )
        response = await DashboardService(session).get_dashboard(
            workspace_id, now=frozen_now
        )
        after = await session.scalar(
            select(func.count(QueuePublishAttempt.id)).where(
                QueuePublishAttempt.queue_id == queue_item.id
            )
        )

    summary = response.automation.observability
    assert summary is not None
    assert summary.latest_run_id == run_id
    assert summary.latest_run_stale is True
    assert summary.unresolved_telegram_attempt_count == 1
    assert any(
        alert.alert_type == "telegram_unresolved_attempt" for alert in summary.alerts
    )
    assert before == after == 1


async def test_postgres_connected_discovery_to_queue_to_dashboard_flow(
    pg_session_factory, monkeypatch
):
    """Verify cross-component continuity without invoking a live provider."""
    owner, workspace_id, run_id = await _seed_workspace(pg_session_factory, "connected-a")
    _, other_workspace_id, _ = await _seed_workspace(pg_session_factory, "connected-b")
    affiliate_url = "https://affiliate.example/connected-flow"
    channel_id = uuid4()
    product_id = uuid4()

    async with pg_session_factory() as session:
        policy = await session.scalar(
            select(AutomationPolicy).where(AutomationPolicy.workspace_id == workspace_id)
        )
        assert policy is not None
        session.add(
            TelegramChannel(
                id=channel_id,
                workspace_id=workspace_id,
                telegram_channel_id=f"connected-{uuid4().hex}",
                title="Connected test channel",
                is_active=True,
                bot_permission_status=BotPermissionStatus.GRANTED,
                can_post_messages=True,
                can_edit_messages=True,
                can_delete_messages=True,
            )
        )
        policy.provider = "telegram"
        policy.telegram_channel_id = channel_id
        policy.keywords = "connected synthetic"
        policy.products_per_run = 1
        policy.posts_per_day = 1
        policy.preferred_time_local = time(23, 0)
        session.add(
            Product(
                id=product_id,
                aliexpress_product_id=f"connected-{uuid4().hex}",
                title="Connected synthetic product",
                description="Synthetic product for non-live validation",
                price=Decimal("10.00"),
                discount=Decimal("10"),
                rating=Decimal("4.5"),
                sales=100,
                reviews=10,
                image_url="https://example.com/connected.jpg",
                product_url="https://example.com/product",
                affiliate_url=affiliate_url,
                commission_rate=Decimal("5"),
                status=ProductStatus.ACTIVE,
            )
        )
        await session.commit()

    async with pg_session_factory() as session:
        discovery = await AutomationDiscoveryService(session).preview(owner, workspace_id)
        assert discovery.selected_count == 1
        assert discovery.selected_products[0].product_id == product_id

    async def fake_preview(self, user, selected_workspace_id, payload, *, authorize_policy=True):
        del self, user, payload, authorize_policy
        policy_id = await _policy_id(pg_session_factory, selected_workspace_id)
        return AutomationContentPreviewResponse(
            workspace_id=selected_workspace_id,
            policy_id=policy_id,
            policy_revision=1,
            generated_at=datetime.now(UTC),
            requested_max_products=1,
            selected_count=1,
            generated_count=1,
            failed_count=0,
            provider="openai",
            results=[
                AutomationContentProductResult(
                    product_id=product_id,
                    selection_rank=1,
                    recommendation_score=80.0,
                    status="generated",
                    content="محتوى اصطناعي آمن",
                    affiliate_url=affiliate_url,
                )
            ],
        )

    monkeypatch.setattr(
        "app.services.automation_queue.AutomationContentGenerationService.preview",
        fake_preview,
    )
    async with pg_session_factory() as session:
        prepared = await AutomationQueueService(session).prepare(
            owner,
            workspace_id,
            AutomationQueuePrepareRequest(
                expected_policy_revision=1,
                max_products=1,
                acknowledge_ai_cost=True,
                confirm_scheduled_publishing=True,
                idempotency_key="connected-flow-1",
            ),
        )
        assert prepared.scheduled_count == 1
        queue_id = prepared.results[0].queue_item_id
        assert queue_id is not None
        queue_item = await session.get(QueueItem, queue_id)
        assert queue_item is not None
        assert queue_item.product_id == product_id
        assert queue_item.button_url == affiliate_url
        assert queue_item.button_url != "https://example.com/product"

        run_item = await session.scalar(
            select(AutomationRunItem).where(
                AutomationRunItem.run_id == run_id,
                AutomationRunItem.product_id.is_(None),
            )
        )
        assert run_item is not None
        run_item.product_id = product_id
        run_item.status = "queued"
        run_item.generation_state = "succeeded"
        run_item.generated_content = "محتوى اصطناعي آمن"
        run_item.affiliate_url_snapshot = affiliate_url
        run_item.queue_item_id = queue_id
        run_item.queue_created_at = datetime.now(UTC)
        run = await session.get(AutomationRun, run_id)
        assert run is not None
        run.selected_count = 1
        run.generated_count = 1
        run.queued_count = 1
        queue_item.status = QueueStatus.PUBLISHED
        queue_item.published_at = datetime.now(UTC)
        session.add(
            QueuePublishAttempt(
                queue_id=queue_id,
                attempt_number=1,
                provider="telegram",
                status="succeeded",
                content_hash="b" * 64,
                idempotency_expires_at=datetime.now(UTC) + timedelta(days=1),
                occurred_at=datetime.now(UTC),
                provider_chat_id="connected-test-chat",
                provider_message_id=12345,
            )
        )
        await session.commit()

    monkeypatch.setattr(
        "app.repositories.dashboard.get_settings",
        lambda: type(
            "Settings",
            (),
            {
                "automation_ai_budget_enabled": True,
                "automation_ai_workspace_daily_request_limit": 10,
                "automation_ai_global_daily_request_limit": 20,
                "automation_ai_workspace_daily_token_limit": 2_000,
                "automation_ai_global_daily_token_limit": 4_000,
                "automation_ai_max_output_tokens": 100,
            },
        )(),
    )
    async with pg_session_factory() as session:
        dashboard = await DashboardService(session).get_dashboard(
            workspace_id, now=datetime.now(UTC)
        )
        other_dashboard = await DashboardService(session).get_dashboard(
            other_workspace_id, now=datetime.now(UTC)
        )
        attempt_count = await session.scalar(
            select(func.count(QueuePublishAttempt.id)).where(
                QueuePublishAttempt.queue_id == queue_id
            )
        )

    assert dashboard.automation.observability is not None
    assert dashboard.automation.observability.published_count == 1
    assert dashboard.publishing.by_provider.telegram.published == 1
    assert dashboard.automation.observability.budget.accounted_requests == 4
    assert dashboard.automation.observability.budget.accounted_tokens == 537
    assert attempt_count == 1
    assert other_dashboard.publishing.by_provider.telegram.published == 0


async def _policy_id(session_factory, workspace_id):
    async with session_factory() as session:
        return await session.scalar(
            select(AutomationPolicy.id).where(AutomationPolicy.workspace_id == workspace_id)
        )
