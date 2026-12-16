"""Focused PostgreSQL invariants for workspace activation controls."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.auth.models import User
from app.core.enums import UserRole
from app.models.automation_activation import AutomationControlAudit, WorkspaceAutomationActivation
from app.models.workspace import Workspace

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
async def session_factory(postgres_migrated):
    engine = create_async_engine(POSTGRES_URL, pool_size=4, max_overflow=4)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def test_activation_is_workspace_unique_under_concurrent_inserts(session_factory):
    async with session_factory() as session:
        actor = User(
            email=f"activation-pg-{uuid4().hex}@example.com",
            hashed_password="test-hash",
            full_name="Activation PostgreSQL Test",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"activation-pg-{uuid4().hex}")
        session.add_all([actor, workspace])
        await session.commit()
        workspace_id = workspace.id
        actor_id = actor.id
    changed_at = datetime.now(UTC)

    async def commit_activation():
        async with session_factory() as session:
            session.add(
                WorkspaceAutomationActivation(
                    workspace_id=workspace_id,
                    policy_revision=1,
                    active=True,
                    changed_by_id=actor_id,
                    changed_at=changed_at,
                    reason="concurrent test",
                )
            )
            try:
                await session.commit()
                return None
            except IntegrityError as exc:
                await session.rollback()
                return exc

    results = await asyncio.gather(commit_activation(), commit_activation())
    assert sum(result is None for result in results) == 1
    assert sum(isinstance(result, IntegrityError) for result in results) == 1


async def test_control_audit_logical_key_is_append_only_unique(session_factory):
    async with session_factory() as session:
        actor = User(
            email=f"audit-pg-{uuid4().hex}@example.com",
            hashed_password="test-hash",
            full_name="Audit PostgreSQL Test",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"audit-pg-{uuid4().hex}")
        session.add_all([actor, workspace])
        await session.commit()
        workspace_id = workspace.id
        actor_id = actor.id
        logical_key = f"activation-enable:{workspace_id}:same"
        occurred_at = datetime.now(UTC)
        session.add_all(
            [
                AutomationControlAudit(
                        workspace_id=workspace_id,
                        actor_id=actor_id,
                    action="activation_enable",
                    outcome="succeeded",
                    reason="first",
                    before_state="inactive",
                    after_state="active",
                    logical_key=logical_key,
                    occurred_at=occurred_at,
                ),
                AutomationControlAudit(
                        workspace_id=workspace_id,
                        actor_id=actor_id,
                    action="activation_enable",
                    outcome="succeeded",
                    reason="duplicate",
                    before_state="inactive",
                    after_state="active",
                    logical_key=logical_key,
                    occurred_at=occurred_at,
                ),
            ]
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

        rows = await session.scalars(
            select(AutomationControlAudit).where(
                    AutomationControlAudit.workspace_id == workspace_id
            )
        )
        assert list(rows) == []
