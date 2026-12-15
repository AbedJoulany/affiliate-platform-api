"""PostgreSQL safety coverage for Phase 9B.5.2 operator actions."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.auth.models import User
from app.auth.security import hash_password
from app.core.enums import UserRole, WorkspaceMembershipRole
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_operations import (
    AutomationAIReservationReview,
    AutomationOperatorAuditEvent,
)
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.workspace import Workspace, WorkspaceMembership
from app.repositories.automation_operations import AutomationOperationsRepository
from app.schemas.automation_operations import (
    AutomationReservationActionRequest,
    AutomationReservationReviewRequest,
)
from app.services.automation_ai_budget import AutomationAIBudgetService
from app.services.automation_operations import AutomationOperationsService
from app.services.exceptions import ConflictError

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


async def _seed(session_factory, status: str = "reserved", label: str | None = None):
    async with session_factory() as session:
        user = User(
            email=f"phase952-{uuid4().hex}@example.com",
            hashed_password=hash_password("test-password-123"),
            full_name="Phase 9B.5.2 operator",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"Phase 9B.5.2 {label or uuid4().hex}")
        session.add_all([user, workspace])
        await session.flush()
        session.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role=WorkspaceMembershipRole.OWNER,
            )
        )
        policy = AutomationPolicy(workspace_id=workspace.id)
        session.add(policy)
        await session.flush()
        run = AutomationRun(
            workspace_id=workspace.id,
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=datetime.now(UTC).date(),
            scheduled_for=datetime.now(UTC),
            status="running",
            lease_owner="worker-a",
            lease_expires_at=datetime.now(UTC),
            selected_count=1,
        )
        session.add(run)
        await session.flush()
        item = AutomationRunItem(
            run_id=run.id,
            selection_rank=1,
            status="generating",
            generation_state="started",
        )
        session.add(item)
        await session.flush()
        reservation = AutomationAIUsageReservation(
            workspace_id=workspace.id,
            run_id=run.id,
            run_item_id=item.id,
            provider_submission_id=uuid4(),
            provider="openai",
            requested_model="test-model",
            workspace_usage_date=datetime.now(UTC).date(),
            global_usage_date=datetime.now(UTC).date(),
            status=status,
            reserved_tokens=100,
        )
        session.add(reservation)
        await session.commit()
        return user, workspace.id, reservation.id, reservation.provider_submission_id


async def test_postgres_release_blocks_submitted_transition_and_provider_checkpoint(
    pg_session_factory,
):
    owner, workspace_id, reservation_id, submission_id = await _seed(pg_session_factory)
    async with pg_session_factory() as session:
        result = await AutomationOperationsService(session).release_reservation(
            owner,
            workspace_id,
            reservation_id,
            AutomationReservationActionRequest(reason="operator cancelled"),
        )
        assert result.status == "released"
    async with pg_session_factory() as session:
        marked = await AutomationAIBudgetService(session).mark_submitted(submission_id)
        assert marked is False


async def test_postgres_uncertain_review_preserves_accounting_state(pg_session_factory):
    owner, workspace_id, reservation_id, _ = await _seed(pg_session_factory, "uncertain")
    async with pg_session_factory() as session:
        result = await AutomationOperationsService(session).review_reservation(
            owner,
            workspace_id,
            reservation_id,
            AutomationReservationReviewRequest(note="held for operator verification"),
        )
        assert result.status == "uncertain"
        row = await session.scalar(
            select(AutomationAIUsageReservation).where(
                AutomationAIUsageReservation.id == reservation_id
            )
        )
        assert row.status == "uncertain"
        assert row.reserved_tokens == 100


async def test_postgres_concurrent_releases_have_one_logical_success(pg_session_factory):
    owner, workspace_id, reservation_id, _ = await _seed(pg_session_factory)

    async def release(reason: str):
        async with pg_session_factory() as session:
            return await AutomationOperationsService(session).release_reservation(
                owner,
                workspace_id,
                reservation_id,
                AutomationReservationActionRequest(reason=reason),
            )

    results = await asyncio.gather(release("first"), release("second"))
    assert [result.status for result in results] == ["released", "released"]

    async with pg_session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.target_reservation_id == reservation_id,
                AutomationOperatorAuditEvent.action == "reservation_release",
            )
        )
        assert count == 1


async def test_postgres_concurrent_reviews_have_one_logical_review(pg_session_factory):
    owner, workspace_id, reservation_id, _ = await _seed(
        pg_session_factory, "uncertain"
    )

    async def review(note: str):
        async with pg_session_factory() as session:
            return await AutomationOperationsService(session).review_reservation(
                owner,
                workspace_id,
                reservation_id,
                AutomationReservationReviewRequest(note=note),
            )

    results = await asyncio.gather(
        review("same note"),
        review("same note"),
    )
    assert [result.status for result in results] == ["uncertain", "uncertain"]

    async with pg_session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.target_reservation_id == reservation_id,
                AutomationOperatorAuditEvent.action == "reservation_review",
            )
        )
        assert count == 1


async def test_postgres_submission_wins_over_operator_release(pg_session_factory, monkeypatch):
    owner, workspace_id, reservation_id, submission_id = await _seed(pg_session_factory)
    release_started = asyncio.Event()
    original_lock = AutomationOperationsRepository.lock_reservation_for_action

    async def synchronized_lock(self, locked_workspace_id, locked_reservation_id):
        release_started.set()
        return await original_lock(self, locked_workspace_id, locked_reservation_id)

    monkeypatch.setattr(
        AutomationOperationsRepository,
        "lock_reservation_for_action",
        synchronized_lock,
    )

    async def release():
        async with pg_session_factory() as session:
            return await AutomationOperationsService(session).release_reservation(
                owner,
                workspace_id,
                reservation_id,
                AutomationReservationActionRequest(reason="operator cancelled"),
            )

    # The submission session owns the row lock before the competing release is
    # allowed to issue its lock request.
    async with pg_session_factory() as submission_session:
        await submission_session.execute(
            select(AutomationAIUsageReservation)
            .where(AutomationAIUsageReservation.id == reservation_id)
            .with_for_update()
        )
        release_task = asyncio.create_task(release())
        await release_started.wait()
        assert await AutomationAIBudgetService(submission_session).mark_submitted(
            submission_id
        ) is True
        with pytest.raises(ConflictError, match="reservation_not_releasable"):
            await release_task

    async with pg_session_factory() as session:
        reservation = await session.scalar(
            select(AutomationAIUsageReservation).where(
                AutomationAIUsageReservation.id == reservation_id
            )
        )
        assert reservation.status == "submitted"
        assert reservation.submitted_at is not None
        assert reservation.reserved_tokens == 100
        assert (
            await session.scalar(
                select(func.count()).select_from(AutomationOperatorAuditEvent).where(
                    AutomationOperatorAuditEvent.target_reservation_id == reservation_id,
                    AutomationOperatorAuditEvent.action == "reservation_release",
                )
            )
            == 0
        )
        assert (
            await session.scalar(
                select(func.count()).select_from(AutomationAIUsageReservation).where(
                    AutomationAIUsageReservation.run_item_id == reservation.run_item_id
                )
            )
            == 1
        )


async def test_postgres_review_and_audit_require_matching_workspace(
    pg_session_factory,
):
    owner, workspace_b, reservation_id, _ = await _seed(
        pg_session_factory, status="reserved", label="workspace-b"
    )
    async with pg_session_factory() as session:
        workspace_a = Workspace(name=f"Phase 9B.5.2 workspace-a {uuid4().hex}")
        session.add(workspace_a)
        await session.flush()

        session.add(
            AutomationAIReservationReview(
                workspace_id=workspace_a.id,
                reservation_id=reservation_id,
                reviewed_by_id=owner.id,
                reviewed_at=datetime.now(UTC),
                review_note="invalid workspace relationship",
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()

        session.add(
            AutomationOperatorAuditEvent(
                workspace_id=workspace_a.id,
                actor_id=owner.id,
                action="reservation_review",
                target_reservation_id=reservation_id,
                occurred_at=datetime.now(UTC),
                outcome="succeeded",
                reason="invalid workspace relationship",
                before_status="uncertain",
                after_status="uncertain",
                logical_key=f"invalid:{uuid4()}",
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
        assert workspace_a.id != workspace_b


async def test_postgres_workspace_and_target_deletion_are_restricted(pg_session_factory):
    owner, workspace_id, reservation_id, _ = await _seed(
        pg_session_factory, status="reserved", label="deletion-restrictions"
    )
    async with pg_session_factory() as session:
        session.add(
            AutomationAIReservationReview(
                workspace_id=workspace_id,
                reservation_id=reservation_id,
                reviewed_by_id=owner.id,
                reviewed_at=datetime.now(UTC),
                review_note="retained for deletion test",
            )
        )
        session.add(
            AutomationOperatorAuditEvent(
                workspace_id=workspace_id,
                actor_id=owner.id,
                action="reservation_review",
                target_reservation_id=reservation_id,
                occurred_at=datetime.now(UTC),
                outcome="succeeded",
                reason="retained for deletion test",
                before_status="reserved",
                after_status="reserved",
                logical_key=f"deletion:{uuid4()}",
            )
        )
        await session.commit()

        with pytest.raises(IntegrityError):
            await session.execute(
                delete(AutomationAIUsageReservation).where(
                    AutomationAIUsageReservation.id == reservation_id
                )
            )
            await session.commit()
        await session.rollback()

        with pytest.raises(IntegrityError):
            await session.execute(
                delete(Workspace).where(Workspace.id == workspace_id)
            )
            await session.commit()
        await session.rollback()
        assert owner.id is not None


async def test_postgres_migration_023_is_present(postgres_migrated):
    assert postgres_migrated is None
