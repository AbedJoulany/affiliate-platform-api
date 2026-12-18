"""Focused PostgreSQL acceptance coverage for durable automation recovery."""

from __future__ import annotations

import os
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.aliexpress.schemas import AliExpressProductData
from app.aliexpress.types import AliExpressAPISort, DiscoveryMode, ProductSortOption
from app.auth.models import User
from app.core.enums import BotPermissionStatus, ProductStatus, QueueStatus, UserRole
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_evidence import AutomationDiscoveryEvidence
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.product import Product
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace import Workspace
from app.models.workspace_settings import WorkspaceSettings
from app.schemas.discovery import ProductDiscoveryResponse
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


async def test_bounded_orchestration_persists_sanitized_discovery_evidence(
    pg_session_factory, monkeypatch
):
    """Exercise bounded discovery through orchestration with a mocked provider."""

    from app.services.automation_content import AutomationContentPreviewResponse
    from app.services.automation_orchestration import AutomationOrchestrationService
    from app.services.product_discovery import (
        DiscoveryDiagnostics,
        DiscoveryResult,
        ProductDiscoveryService,
    )

    now = datetime.now(UTC).replace(microsecond=0)
    async with pg_session_factory() as session:
        owner = User(
            email=f"bounded-evidence-{uuid4().hex}@example.com",
            hashed_password="test-hash",
            full_name="Bounded Evidence Owner",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"bounded-evidence-{uuid4().hex}")
        session.add_all([owner, workspace])
        await session.flush()
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=f"bounded-{uuid4().hex}",
            title="Bounded evidence destination",
            bot_permission_status=BotPermissionStatus.GRANTED,
            can_post_messages=True,
            is_active=True,
        )
        session.add(channel)
        await session.flush()
        policy = AutomationPolicy(
            workspace_id=workspace.id,
            revision=1,
            enabled=True,
            provider="telegram",
            ai_provider="gemini",
            telegram_channel_id=channel.id,
            products_per_run=1,
            posts_per_day=1,
            keywords="bounded-fixture",
            preferred_time_local=(now - timedelta(minutes=1)).time(),
        )
        bounded_workspace_id = workspace.id
        bounded_channel_id = channel.id
        session.add_all(
            [
                policy,
                WorkspaceSettings(workspace_id=bounded_workspace_id, timezone="UTC"),
                WorkspaceAutomationActivation(
                    workspace_id=bounded_workspace_id,
                    policy_revision=1,
                    active=True,
                    changed_by_id=owner.id,
                    changed_at=now,
                    reason="bounded evidence validation",
                ),
            ]
        )
        await session.flush()
        bounded_policy_id = policy.id
        bounded_policy_revision = 1
        await session.commit()

        class BoundedSettings:
            automation_bounded_mode_enabled = True
            automation_workspace_activation_enabled = True
            automation_bounded_workspace_id = bounded_workspace_id
            automation_bounded_destination_id = bounded_channel_id
            automation_bounded_cycle_date = now.date()
            automation_bounded_recovery_window_minutes = 120
            automation_bounded_execution_timeout_seconds = 900
            automation_bounded_discovery_page_size = 20

        monkeypatch.setattr(
            "app.services.automation_orchestration.get_settings",
            lambda: BoundedSettings(),
        )
        monkeypatch.setattr(
            "app.services.automation_orchestration.automation_execution_available",
            lambda *_args, **_kwargs: True,
        )

        async def allow_execution(*_args, **_kwargs):
            return True

        monkeypatch.setattr(
            "app.services.automation_orchestration.automation_execution_permitted",
            allow_execution,
        )

        product_data = AliExpressProductData(
            aliexpress_product_id=f"bounded-product-{uuid4().hex}",
            title="Bounded discovery product",
            description="Synthetic provider result",
            price=Decimal("19.99"),
            discount=Decimal("12.00"),
            rating=Decimal("4.80"),
            sales=250,
            reviews=31,
            image_url="https://example.test/bounded.png",
            product_url="https://example.test/bounded-product",
            promotion_url="https://affiliate.example/bounded?ref=a%2Bb&x=two%26one",
            currency="USD",
        )

        provider_calls = 0

        async def fake_discover(service, query):
            nonlocal provider_calls
            provider_calls += 1
            assert query.mode is DiscoveryMode.HOT
            assert query.sort is ProductSortOption.ORDERS_DESC
            assert query.page == 1
            assert query.page_size == 20
            assert query.persist is True
            assert query.keywords == "bounded-fixture"
            assert service.importer is not None
            await service.importer.upsert_many([product_data])
            diagnostics = DiscoveryDiagnostics(
                api_method="aliexpress.affiliate.hotproduct.query",
                mode=query.mode.value,
                page=query.page,
                page_size=query.page_size,
                sort=query.sort.value,
                country="IL",
                keywords_present=True,
                raw_product_count=1,
                normalized_product_count=1,
                affiliate_eligible_count=1,
                http_status=200,
                provider_status="success",
            )
            return DiscoveryResult(
                response=ProductDiscoveryResponse(
                    items=[service._to_discovered_read(product_data)],
                    total=1,
                    skip=0,
                    limit=query.page_size,
                    page=1,
                    total_pages=1,
                    mode=query.mode,
                    sort=query.sort,
                    persisted_count=1,
                ),
                products=[product_data],
                diagnostics=diagnostics,
            )

        async def fake_preview(
            _service,
            run_workspace_id,
            payload,
            _run_id,
            *,
            on_selected,
            **_kwargs,
        ):
            assert run_workspace_id == bounded_workspace_id
            assert payload.max_products == 1
            product = await session.scalar(
                select(Product).where(
                    Product.aliexpress_product_id == product_data.aliexpress_product_id
                )
            )
            assert product is not None
            await on_selected(
                [SimpleNamespace(product_id=product.id, rank=1, recommendation_score=91.0)]
            )
            return AutomationContentPreviewResponse(
                workspace_id=bounded_workspace_id,
                policy_id=bounded_policy_id,
                policy_revision=bounded_policy_revision,
                generated_at=datetime.now(UTC),
                requested_max_products=1,
                selected_count=1,
                generated_count=0,
                failed_count=0,
                provider="gemini",
                results=[],
            )

        monkeypatch.setattr(ProductDiscoveryService, "discover", fake_discover)
        monkeypatch.setattr(
            "app.services.automation_orchestration.AutomationContentGenerationService.preview_for_run",
            fake_preview,
        )
        service = AutomationOrchestrationService(session)
        result = await service.dispatch_due(now_utc=now)
        assert result["claimed"] == 1

        run = await session.scalar(
            select(AutomationRun).where(AutomationRun.workspace_id == bounded_workspace_id)
        )
        assert run is not None
        await session.refresh(run)
        evidence = await session.scalar(
            select(AutomationDiscoveryEvidence).where(
                AutomationDiscoveryEvidence.run_id == run.id
            )
        )
        product = await session.scalar(
            select(Product).where(
                Product.aliexpress_product_id == product_data.aliexpress_product_id
            )
        )
        assert run.workspace_id == bounded_workspace_id
        assert run.bounded_mode is True
        assert provider_calls == 1, (
            f"run_discovery_request_count={run.discovery_request_count} "
            f"run_status={run.status} run_error={run.error_category} "
            f"run_summary={run.error_summary}"
        )
        assert run.discovery_request_count == 1
        assert evidence is not None
        assert evidence.provider == "aliexpress"
        assert evidence.api_method == "aliexpress.affiliate.hotproduct.query"
        assert evidence.policy_sort == ProductSortOption.ORDERS_DESC.value
        assert evidence.provider_sort == AliExpressAPISort.LAST_VOLUME_DESC.value
        assert evidence.page_size == 20
        assert evidence.http_status == 200
        assert evidence.provider_status == "success"
        assert evidence.raw_product_count == 1
        assert evidence.normalized_product_count == 1
        assert evidence.affiliate_eligible_count == 1
        assert evidence.policy_eligible_count == 1
        assert evidence.selected_count == 1
        assert evidence.terminal_outcome == "eligible_products_available"
        assert evidence.rejection_counts == {
            "missing_affiliate_url": 0,
            "not_persisted_or_not_found": 0,
        }
        assert product is not None
        assert product.affiliate_url == product_data.promotion_url
        evidence_text = repr(evidence)
        assert product_data.promotion_url not in evidence_text

        async with pg_session_factory() as independent_session:
            independently_loaded_run = await independent_session.scalar(
                select(AutomationRun).where(AutomationRun.id == run.id)
            )
            assert independently_loaded_run is not None
            assert independently_loaded_run.discovery_request_count == 1

        second_result = await service.dispatch_due(now_utc=now + timedelta(seconds=1))
        assert second_result["claimed"] == 0
        assert provider_calls == 1
