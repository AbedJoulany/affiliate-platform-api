"""Disposable PostgreSQL lifecycle coverage for migration 027."""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(
    not POSTGRES_URL, reason="Requires isolated TEST_POSTGRES_URL"
)


def test_migration_027_preserves_legacy_data_and_recreates_evidence_schema():
    """027 is additive; downgrade intentionally removes only Step 4B data."""

    config = Config("alembic.ini")
    command.downgrade(config, "026")
    legacy_id = str(uuid4())

    async def seed_legacy_record() -> None:
        engine = create_async_engine(POSTGRES_URL)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO workspaces (id, name) "
                        "VALUES (:id, :name)"
                    ),
                    {"id": legacy_id, "name": "legacy-026-record"},
                )
        finally:
            await engine.dispose()

    asyncio.run(seed_legacy_record())
    command.upgrade(config, "027")

    async def verify_upgraded_schema() -> None:
        engine = create_async_engine(POSTGRES_URL)
        try:
            async with engine.begin() as connection:
                legacy = await connection.scalar(
                    text("SELECT name FROM workspaces WHERE id = :id"),
                    {"id": legacy_id},
                )
                evidence_table = await connection.scalar(
                    text("SELECT to_regclass('public.automation_discovery_evidence')")
                )
                queue_columns = {
                    row[0]
                    for row in (
                        await connection.execute(
                            text(
                                "SELECT column_name FROM information_schema.columns "
                                "WHERE table_name = 'queue_items' AND column_name IN "
                                "('automation_run_item_id', 'affiliate_url_fingerprint')"
                            )
                        )
                    ).all()
                }
                assert legacy == "legacy-026-record"
                assert evidence_table == "automation_discovery_evidence"
                assert queue_columns == {
                    "automation_run_item_id",
                    "affiliate_url_fingerprint",
                }
        finally:
            await engine.dispose()

    asyncio.run(verify_upgraded_schema())
    command.downgrade(config, "026")

    async def verify_downgrade() -> None:
        engine = create_async_engine(POSTGRES_URL)
        try:
            async with engine.begin() as connection:
                legacy = await connection.scalar(
                    text("SELECT name FROM workspaces WHERE id = :id"),
                    {"id": legacy_id},
                )
                evidence_table = await connection.scalar(
                    text("SELECT to_regclass('public.automation_discovery_evidence')")
                )
                assert legacy == "legacy-026-record"
                assert evidence_table is None
        finally:
            await engine.dispose()

    asyncio.run(verify_downgrade())
    command.upgrade(config, "027")
