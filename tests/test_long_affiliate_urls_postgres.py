"""PostgreSQL regression coverage for long affiliate URL preservation."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.product import Product
from app.models.queue import QueueItem
from app.models.workspace import Workspace

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not POSTGRES_URL, reason="Requires isolated TEST_POSTGRES_URL"),
]


@pytest.fixture(scope="module")
def postgres_at_023():
    assert os.environ.get("DATABASE_URL") == POSTGRES_URL
    command.upgrade(Config("alembic.ini"), "023")

    async def insert_legacy_product():
        engine = create_async_engine(POSTGRES_URL)
        try:
            session_factory = async_sessionmaker(engine, expire_on_commit=False)
            async with session_factory() as session:
                legacy_product = Product(
                    aliexpress_product_id=uuid4().hex[:12],
                    title="Legacy URL product",
                    price=Decimal("9.00"),
                    image_url="https://example.com/legacy.jpg",
                    product_url="https://www.aliexpress.com/item/legacy.html",
                    affiliate_url="https://s.click.aliexpress.com/e/_legacy",
                )
                session.add(legacy_product)
                await session.commit()
                return legacy_product.id
        finally:
            await engine.dispose()

    legacy_product_id = asyncio.run(insert_legacy_product())
    command.upgrade(Config("alembic.ini"), "024")
    command.upgrade(Config("alembic.ini"), "head")
    yield legacy_product_id


@pytest.fixture
async def session_factory(postgres_at_023):
    engine = create_async_engine(POSTGRES_URL, pool_size=2, max_overflow=2)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


async def test_long_affiliate_urls_round_trip_and_downgrade_refuses_truncation(
    session_factory, postgres_at_023
):
    long_url = "https://s.click.aliexpress.com/e/_long?tracking=" + "a" * 1400

    async with session_factory() as session:
        legacy_row = await session.get(Product, postgres_at_023)
        assert legacy_row is not None
        assert legacy_row.affiliate_url == "https://s.click.aliexpress.com/e/_legacy"

        workspace = Workspace(name=f"long-url-{uuid4().hex}")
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
        product = Product(
            aliexpress_product_id=uuid4().hex[:12],
            title="Long URL product",
            price=Decimal("10.00"),
            image_url="https://example.com/image.jpg",
            product_url="https://www.aliexpress.com/item/1.html",
            affiliate_url=long_url,
        )
        session.add_all([run, product])
        await session.flush()

        queue_item = QueueItem(
            workspace_id=workspace.id,
            product_id=product.id,
            content="Synthetic long URL content",
            button_url=long_url,
        )
        run_item = AutomationRunItem(
            run_id=run.id,
            product_id=product.id,
            selection_rank=1,
            status="generated",
            generation_state="succeeded",
            affiliate_url_snapshot=long_url,
        )
        session.add_all([queue_item, run_item])
        await session.commit()

        rows = await session.execute(
            select(Product, QueueItem, AutomationRunItem)
            .join(QueueItem, QueueItem.product_id == Product.id)
            .join(AutomationRunItem, AutomationRunItem.product_id == Product.id)
            .where(Product.id == product.id)
        )
        product_row, queue_row, run_item_row = rows.one()
        assert product_row.affiliate_url == long_url
        assert queue_row.button_url == long_url
        assert run_item_row.affiliate_url_snapshot == long_url

    with pytest.raises(RuntimeError, match="exceed 512 characters"):
        await asyncio.to_thread(command.downgrade, Config("alembic.ini"), "023")

    # The failed downgrade leaves the schema and data untouched.
