"""Focused PostgreSQL acceptance coverage for the durable two-day pilot ledger."""

from __future__ import annotations

import asyncio
import os
from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from alembic.config import Config
from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.models.automation_policy import AutomationPolicy
from app.models.channel import TelegramChannel
from app.models.workspace import Workspace
from app.services.automation_pilot import AutomationPilotService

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
    config = Config("alembic.ini")
    command.upgrade(config, "027")
    command.upgrade(config, "head")
    yield


@pytest.fixture
async def pg_session_factory(postgres_migrated):
    engine = create_async_engine(POSTGRES_URL, pool_size=8, max_overflow=8)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


async def _create_active_pilot(session_factory, label: str):
    async with session_factory() as session:
        workspace = Workspace(name=f"pilot-pg-{label}-{uuid4().hex}")
        session.add(workspace)
        await session.flush()
        policy = AutomationPolicy(workspace_id=workspace.id)
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=f"pilot-{uuid4().hex}",
            can_post_messages=True,
        )
        session.add_all([policy, channel])
        await session.flush()
        pilot = await AutomationPilotService(session).create(
            workspace_id=workspace.id,
            policy_id=policy.id,
            telegram_channel_id=channel.id,
            start_date=date(2026, 12, 25),
            end_date=date(2026, 12, 26),
        )
        pilot.status = "active"
        await session.commit()
        return workspace.id, pilot.id


async def _slots(session_factory, pilot_id):
    async with session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(AutomationPilotSlot)
                    .where(AutomationPilotSlot.pilot_id == pilot_id)
                    .order_by(AutomationPilotSlot.scheduled_for)
                )
            ).all()
        )


async def test_concurrent_claims_create_one_run_slot_ledger_entry(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "claim")
    slot = (await _slots(pg_session_factory, pilot_id))[0]
    now = slot.scheduled_for + timedelta(minutes=1)

    async def claim():
        async with pg_session_factory() as session:
            result = await AutomationPilotService(session).claim_due_slot(pilot_id, now=now)
            await session.commit()
            return result.id if result else None

    results = await asyncio.gather(claim(), claim())
    assert [value for value in results if value is not None] == [slot.id]


async def test_concurrent_publication_and_ai_reservations_respect_pilot_caps(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "caps")
    slot_rows = await _slots(pg_session_factory, pilot_id)
    async with pg_session_factory() as session:
        for slot in slot_rows:
            await session.execute(
                AutomationPilotSlot.__table__.update()
                .where(AutomationPilotSlot.id == slot.id)
                .values(status="claimed")
            )
        await session.commit()

    async def reserve(slot_id, method):
        async with pg_session_factory() as session:
            try:
                await getattr(AutomationPilotService(session), method)(slot_id)
                await session.commit()
                return True
            except Exception:
                await session.rollback()
                return False

    publication_results = await asyncio.gather(
        *(reserve(slot.id, "reserve_publication") for slot in slot_rows)
    )
    ai_results = await asyncio.gather(*(reserve(slot.id, "reserve_ai") for slot in slot_rows))
    assert sum(publication_results) == 6
    assert sum(ai_results) == 6


async def test_expiry_and_missed_slots_close_without_reopening(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "expiry")
    async with pg_session_factory() as session:
        pilot = await session.get(AutomationPilot, pilot_id, with_for_update=True)
        assert pilot is not None
        await AutomationPilotService(session).close_expired(
            pilot, now=pilot.expires_at + timedelta(seconds=1)
        )
        await session.commit()
        assert pilot.status == "closed"

    async with pg_session_factory() as session:
        pilot = await session.get(AutomationPilot, pilot_id)
        assert pilot is not None
        assert await AutomationPilotService(session).claim_due_slot(
            pilot_id, now=pilot.expires_at + timedelta(hours=1)
        ) is None


async def test_migration_028_constraints_and_supported_downgrade(pg_session_factory):
    inspector_engine = create_async_engine(POSTGRES_URL)
    try:
        async with inspector_engine.connect() as connection:
            details = await connection.run_sync(
                lambda conn: (
                    set(inspect(conn).get_table_names()),
                    {
                        item["name"]
                        for item in inspect(conn).get_check_constraints("automation_pilots")
                    },
                )
            )
        tables, checks = details
        assert {"automation_pilots", "automation_pilot_slots"} <= tables
        assert {
            "ck_automation_pilots_max_slots",
            "ck_automation_pilots_daily_publications",
            "ck_automation_pilots_total_publications",
            "ck_automation_pilots_daily_ai_tokens",
            "ck_automation_pilots_total_ai_tokens",
        } <= checks
    finally:
        await inspector_engine.dispose()

    config = Config("alembic.ini")
    await asyncio.to_thread(command.downgrade, config, "027")
    await asyncio.to_thread(command.upgrade, config, "head")
