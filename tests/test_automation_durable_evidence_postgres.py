from __future__ import annotations

import asyncio
import os
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.models.automation_evidence import AutomationDiscoveryEvidence
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.queue import QueueItem
from app.models.workspace import Workspace
from app.services.automation_evidence import affiliate_url_fingerprint

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not POSTGRES_URL, reason="Requires isolated TEST_POSTGRES_URL"),
]


async def test_postgres_durable_evidence_round_trips_without_urls_or_payloads_in_evidence():
    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    engine = create_async_engine(POSTGRES_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    url = "https://affiliate.example/item?tracking=preserved"
    fingerprint = affiliate_url_fingerprint(url)
    try:
        async with session_factory() as session:
            workspace = Workspace(name=f"evidence-{uuid4().hex}")
            session.add(workspace)
            await session.flush()
            policy = AutomationPolicy(workspace_id=workspace.id)
            session.add(policy)
            await session.flush()
            run = AutomationRun(
                workspace_id=workspace.id,
                policy_id=policy.id,
                policy_revision=policy.revision,
                local_date=date.today(),
                scheduled_for=datetime.now(UTC),
                status="completed",
            )
            session.add(run)
            await session.flush()
            evidence = AutomationDiscoveryEvidence(
                run_id=run.id,
                provider="aliexpress",
                api_method="aliexpress.affiliate.hotproduct.query",
                policy_sort="orders_desc",
                provider_sort="LAST_VOLUME_DESC",
                mode="hot",
                page=1,
                page_size=20,
                http_status=200,
                provider_status=None,
                raw_product_count=1,
                normalized_product_count=1,
                affiliate_eligible_count=1,
                policy_eligible_count=1,
                selected_count=1,
                rejection_counts={},
                terminal_outcome="eligible_products_available",
                started_at=run.scheduled_for,
                completed_at=datetime.now(UTC),
            )
            item = AutomationRunItem(
                run_id=run.id,
                selection_rank=1,
                external_product_id="external-evidence-1",
                selection_policy="deterministic_recommendation_rank",
                selection_metrics={"recommendation_score": "0.9"},
                affiliate_url_snapshot=url,
                affiliate_url_fingerprint=fingerprint,
                affiliate_url_continuity_status="generated_match",
            )
            session.add_all([evidence, item])
            await session.flush()
            queue = QueueItem(
                content="synthetic evidence content",
                workspace_id=workspace.id,
                automation_owned=True,
                automation_run_item_id=item.id,
                affiliate_url_fingerprint=fingerprint,
                button_url=url,
            )
            session.add(queue)
            await session.commit()

            persisted = await session.scalar(
                select(AutomationDiscoveryEvidence).where(
                    AutomationDiscoveryEvidence.run_id == run.id
                )
            )
            persisted_item = await session.get(AutomationRunItem, item.id)
            persisted_queue = await session.get(QueueItem, queue.id)
            assert persisted is not None
            assert persisted.http_status == 200
            assert persisted.provider_status is None
            assert persisted.raw_product_count == 1
            assert persisted.rejection_counts == {}
            assert persisted_item is not None
            assert persisted_item.affiliate_url_fingerprint == fingerprint
            assert persisted_queue is not None
            assert persisted_queue.automation_run_item_id == item.id
            assert persisted_queue.affiliate_url_fingerprint == fingerprint
            assert persisted_queue.button_url == url
    finally:
        await engine.dispose()
