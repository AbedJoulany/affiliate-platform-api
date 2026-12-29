"""Controlled-clock helper used only by the isolated pilot browser test."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.models.automation_pilot import AutomationPilot


async def main(pilot_id: UUID) -> None:
    settings = get_settings()
    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        pilot = await session.get(AutomationPilot, pilot_id, with_for_update=True)
        if pilot is None or pilot.status != "active":
            raise RuntimeError("pilot is not active for controlled expiry")
        now = datetime.now(UTC)
        pilot.starts_at = now - timedelta(hours=1)
        pilot.expires_at = now - timedelta(seconds=1)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(UUID(sys.argv[1])))
