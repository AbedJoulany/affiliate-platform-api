"""Focused PostgreSQL acceptance coverage for the durable 12-hour pilot ledger."""

from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile
from datetime import date, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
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
            end_date=date(2026, 12, 25),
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


async def test_restart_after_claim_does_not_reclaim_or_reopen_slot(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "restart-claim")
    slot = (await _slots(pg_session_factory, pilot_id))[0]
    now = slot.scheduled_for + timedelta(minutes=1)
    async with pg_session_factory() as session:
        claimed = await AutomationPilotService(session).claim_due_slot(pilot_id, now=now)
        await session.commit()
        assert claimed is not None
    async with pg_session_factory() as session:
        assert await AutomationPilotService(session).claim_due_slot(pilot_id, now=now) is None


async def test_uncertain_closeout_retains_consumed_capacity(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "uncertain")
    slot = (await _slots(pg_session_factory, pilot_id))[0]
    async with pg_session_factory() as session:
        await session.execute(
            AutomationPilotSlot.__table__.update()
            .where(AutomationPilotSlot.id == slot.id)
            .values(status="claimed")
        )
        await session.commit()
        service = AutomationPilotService(session)
        await service.reserve_publication(slot.id)
        await service.reserve_ai(slot.id)
        await service.finish_slot(
            slot.id,
            status="uncertain",
            now=slot.scheduled_for + timedelta(minutes=1),
            reason="ambiguous_external_submission",
        )
        await session.commit()
    async with pg_session_factory() as session:
        refreshed = await session.get(AutomationPilotSlot, slot.id)
        assert refreshed is not None
        assert refreshed.status == "uncertain"
        assert refreshed.publication_attempt_reserved is True
        assert refreshed.ai_attempt_reserved is True


async def test_disposable_backup_restore_preserves_pilot_and_revision(pg_session_factory):
    _, pilot_id = await _create_active_pilot(pg_session_factory, "backup")
    parsed = urlsplit(POSTGRES_URL.replace("postgresql+asyncpg://", "postgresql://"))
    user = parsed.username or ""
    password = parsed.password or ""
    host = parsed.hostname or "127.0.0.1"
    port = str(parsed.port or 5432)
    source_db = parsed.path.lstrip("/")
    restore_db = f"pilot_restore_{uuid4().hex[:12]}"
    env = {**os.environ, "PGPASSWORD": password}
    source_args = ["-h", host, "-p", port, "-U", user]
    with tempfile.NamedTemporaryFile(suffix=".dump") as dump:
        try:
            subprocess.run(
                [
                    "pg_dump", *source_args, "-Fc", "--no-owner",
                    "--no-acl", "-f", dump.name, source_db,
                ],
                check=True,
                env=env,
            )
            subprocess.run(["createdb", *source_args, restore_db], check=True, env=env)
            restore = subprocess.run(
                [
                    "pg_restore", *source_args, "-d", restore_db,
                    "--no-owner", "--no-acl", dump.name,
                ],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )
            assert restore.returncode in (0, 1)
            if restore.returncode:
                assert (
                    'unrecognized configuration parameter "transaction_timeout"'
                    in restore.stderr
                )
            result = subprocess.run(
                [
                    "psql", *source_args, "-d", restore_db, "-Atqc",
                    "select (select version_num from alembic_version), "
                    "(select count(*) from automation_pilots), "
                    "(select count(*) from automation_pilot_slots), "
                    "(select count(*) from automation_runs)",
                ],
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )
            revision, pilots, slots, runs = result.stdout.strip().split("|")
            assert revision == "029"
            assert int(pilots) >= 1
            assert int(slots) >= 8
            assert int(runs) >= 0
            assert pilot_id
        finally:
            subprocess.run(["dropdb", *source_args, "--if-exists", restore_db], check=True, env=env)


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
    assert sum(publication_results) == 8
    assert sum(ai_results) == 8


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

