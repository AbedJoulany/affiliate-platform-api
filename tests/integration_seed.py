"""Seed disposable Phase 9B.5.4 browser-integration data.

This script is intended only for the isolated CI PostgreSQL database.  It does
not call providers, Queue, Celery, or the automation executor.
"""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.models import User
from app.auth.security import hash_password
from app.core.config import get_settings
from app.core.enums import UserRole, WorkspaceMembershipRole
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.workspace import Workspace, WorkspaceMembership


async def main() -> None:
    settings = get_settings()
    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    email = f"phase954-owner-{uuid4().hex[:12]}@example.test"
    password = "Phase9B5_4-test-only-password"
    today = datetime.now(UTC).date()

    async with session_factory() as session:
        user = User(
            email=email,
            hashed_password=hash_password(password),
            full_name="Phase 9B.5.4 Integration Owner",
            role=UserRole.USER,
        )
        session.add(user)
        await session.flush()
        workspace = Workspace(name="Phase 9B.5.4 disposable workspace", created_by_user_id=user.id)
        session.add(workspace)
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
            local_date=today,
            scheduled_for=datetime.now(UTC),
            status="running",
            selected_count=2,
        )
        session.add(run)
        await session.flush()
        release_item = AutomationRunItem(
            run_id=run.id,
            selection_rank=1,
            status="generating",
            generation_state="started",
        )
        review_item = AutomationRunItem(
            run_id=run.id,
            selection_rank=2,
            status="uncertain",
            generation_state="uncertain",
        )
        session.add_all([release_item, review_item])
        await session.flush()
        release_reservation = AutomationAIUsageReservation(
            workspace_id=workspace.id,
            run_id=run.id,
            run_item_id=release_item.id,
            provider_submission_id=uuid4(),
            provider="openai",
            requested_model="integration-test-model",
            workspace_usage_date=today,
            global_usage_date=today,
            status="reserved",
            reserved_tokens=100,
        )
        review_reservation = AutomationAIUsageReservation(
            workspace_id=workspace.id,
            run_id=run.id,
            run_item_id=review_item.id,
            provider_submission_id=uuid4(),
            provider="openai",
            requested_model="integration-test-model",
            workspace_usage_date=today,
            global_usage_date=today,
            status="uncertain",
            reserved_tokens=200,
        )
        session.add_all([release_reservation, review_reservation])
        await session.commit()
        payload = {
            "user_id": str(user.id),
            "workspace_id": str(workspace.id),
            "release_reservation_id": str(release_reservation.id),
            "review_reservation_id": str(review_reservation.id),
            "email": email,
            "password": password,
        }

    output = Path(os.environ.get("PHASE954_SEED_FILE", "tests/integration-seed.json"))
    output.write_text(json.dumps(payload), encoding="utf-8")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
