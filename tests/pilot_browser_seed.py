"""Seed only the real API prerequisites for the pilot browser scenario."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime, time
from pathlib import Path
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth.models import User
from app.auth.security import hash_password
from app.core.config import get_settings
from app.core.enums import BotPermissionStatus, UserRole, WorkspaceMembershipRole
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_policy import AutomationPolicy
from app.models.channel import TelegramChannel
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.workspace_settings import WorkspaceSettings


async def main() -> None:
    settings = get_settings()
    engine = create_async_engine(str(settings.database_url), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    email = f"d35b1-browser-{uuid4().hex[:12]}@example.com"
    password = "D35B1_browser_test_password"

    async with session_factory() as session:
        user = User(
            email=email,
            hashed_password=hash_password(password),
            full_name="D3.5B.1 Browser Owner",
            role=UserRole.USER,
        )
        workspace = Workspace(name="D3.5B.1 browser workspace", created_by_user_id=user.id)
        session.add_all([user, workspace])
        await session.flush()
        session.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role=WorkspaceMembershipRole.OWNER,
            )
        )
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=f"-100{uuid4().int % 10**8}",
            title="D3.5B.1 browser synthetic channel",
            username="d35b1_browser",
            bot_permission_status=BotPermissionStatus.GRANTED,
            can_post_messages=True,
            can_edit_messages=True,
            can_delete_messages=True,
            is_active=True,
        )
        session.add(channel)
        await session.flush()
        session.add(
            WorkspaceSettings(
                workspace_id=workspace.id,
                timezone="Asia/Jerusalem",
                default_ai_provider="gemini",
                default_content_type="telegram",
            )
        )
        policy = AutomationPolicy(
            workspace_id=workspace.id,
            enabled=True,
            keywords="d35b1-browser",
            provider="telegram",
            telegram_channel_id=channel.id,
            products_per_run=1,
            posts_per_day=8,
            frequency="daily",
            preferred_time_local=time(6, 0),
            ai_provider="gemini",
            content_language="ar",
            content_type="telegram",
        )
        session.add(policy)
        await session.flush()
        session.add(
            WorkspaceAutomationActivation(
                workspace_id=workspace.id,
                policy_revision=policy.revision,
                active=True,
                changed_by_id=user.id,
                changed_at=datetime.now(UTC),
                reason="D3.5B.1 browser integration prerequisite",
            )
        )
        await session.commit()

    output = Path(os.environ.get("D35B_BROWSER_SEED_FILE", "tests/d35b-browser-seed.json"))
    output.write_text(
        json.dumps(
            {
                "email": email,
                "password": password,
                "workspace_id": str(workspace.id),
                "policy_id": str(policy.id),
                "channel_id": str(channel.id),
            }
        ),
        encoding="utf-8",
    )
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
