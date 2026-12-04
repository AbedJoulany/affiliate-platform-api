"""Remove only the synthetic records created by integration_seed.py."""

import asyncio
import json
import os
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.models import User
from app.core.config import get_settings
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_operations import (
    AutomationAIReservationReview,
    AutomationOperatorAuditEvent,
)
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.workspace import Workspace, WorkspaceMembership


async def main() -> None:
    seed_path = Path(os.environ.get("PHASE954_SEED_FILE", "tests/integration-seed.json"))
    if not seed_path.exists():
        return
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    workspace_id = UUID(data["workspace_id"])
    user_id = UUID(data["user_id"])
    settings = get_settings()
    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        reservation_ids = [
            UUID(data["release_reservation_id"]),
            UUID(data["review_reservation_id"]),
        ]
        await session.execute(
            delete(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.workspace_id == workspace_id
            )
        )
        await session.execute(
            delete(AutomationAIReservationReview).where(
                AutomationAIReservationReview.workspace_id == workspace_id
            )
        )
        await session.execute(
            delete(AutomationAIUsageReservation).where(
                AutomationAIUsageReservation.id.in_(reservation_ids)
            )
        )
        run_ids = await session.scalars(
            select(AutomationRun.id).where(AutomationRun.workspace_id == workspace_id)
        )
        run_id_list = list(run_ids)
        if run_id_list:
            await session.execute(
                delete(AutomationRunItem).where(AutomationRunItem.run_id.in_(run_id_list))
            )
            await session.execute(delete(AutomationRun).where(AutomationRun.id.in_(run_id_list)))
        await session.execute(
            delete(AutomationPolicy).where(AutomationPolicy.workspace_id == workspace_id)
        )
        await session.execute(
            delete(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace_id)
        )
        await session.execute(delete(Workspace).where(Workspace.id == workspace_id))
        await session.execute(delete(User).where(User.id == user_id))
        await session.commit()
    await engine.dispose()
    seed_path.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
