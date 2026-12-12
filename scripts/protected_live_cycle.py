"""Disposable setup, evidence collection, and teardown for the protected live-cycle job."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.auth.models import User
from app.auth.security import hash_password
from app.core.database import get_async_session_maker
from app.core.enums import (
    AutomationFrequency,
    AutomationProvider,
    BotPermissionStatus,
    ContentLanguage,
    ContentLength,
    ContentType,
    ToneProfile,
    UserRole,
    WorkspaceMembershipRole,
)
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.workspace_settings import WorkspaceSettings
from app.schemas.automation_policy import AutomationActivationRequest
from app.services.automation_activation import AutomationActivationService


def _output(values: dict[str, object]) -> None:
    for key, value in values.items():
        print(f"{key}={value}")


async def prepare() -> None:
    chat_id = os.environ["TELEGRAM_TEST_CHAT_ID"]
    now = datetime.now(UTC)
    scheduled = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
    if scheduled <= now:
        scheduled += timedelta(minutes=1)

    async with get_async_session_maker()() as session:
        owner = User(
            email=f"gha-live-owner-{uuid4().hex}@example.invalid",
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            full_name="Disposable Live Cycle Owner",
            role=UserRole.USER,
        )
        workspace = Workspace(
            name=f"Disposable bounded live cycle {uuid4().hex}",
            created_by=owner,
        )
        session.add_all([owner, workspace])
        await session.flush()
        session.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=owner.id,
                role=WorkspaceMembershipRole.OWNER,
            )
        )
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=chat_id,
            title="Approved bounded-cycle destination",
            username=os.environ.get("TELEGRAM_TEST_USERNAME"),
            bot_permission_status=BotPermissionStatus.GRANTED,
            can_post_messages=True,
            can_edit_messages=True,
            can_delete_messages=True,
            permissions_checked_at=now,
            permission_detail="Previously approved supervised destination",
            is_active=True,
        )
        session.add(channel)
        await session.flush()
        session.add(
            WorkspaceSettings(
                workspace_id=workspace.id,
                timezone="UTC",
                ui_language="ar",
                default_ai_provider="gemini",
                default_content_type=ContentType.TELEGRAM.value,
                default_content_language=ContentLanguage.AR.value,
                default_content_length=ContentLength.SHORT.value,
                default_tone=ToneProfile.PERSUASIVE.value,
                default_telegram_channel_id=channel.id,
            )
        )
        policy = AutomationPolicy(
            workspace_id=workspace.id,
            revision=1,
            enabled=True,
            provider=AutomationProvider.TELEGRAM.value,
            telegram_channel_id=channel.id,
            keywords="bounded-live-cycle",
            products_per_run=1,
            posts_per_day=1,
            frequency=AutomationFrequency.DAILY.value,
            preferred_time_local=scheduled.time(),
            ai_provider="gemini",
            content_language=ContentLanguage.AR.value,
            content_type=ContentType.TELEGRAM.value,
            content_length=ContentLength.SHORT.value,
            tone=ToneProfile.PERSUASIVE.value,
        )
        session.add(policy)
        await session.flush()
        await session.commit()

        await AutomationActivationService(session).enable(
            owner,
            workspace.id,
            AutomationActivationRequest(
                expected_policy_revision=policy.revision,
                reason="Protected one-cycle live validation",
                idempotency_key=f"gha-live-enable:{uuid4()}",
            ),
        )

        _output(
            {
                "AUTOMATION_BOUNDED_WORKSPACE_ID": workspace.id,
                "AUTOMATION_BOUNDED_DESTINATION_ID": channel.id,
                "AUTOMATION_BOUNDED_CYCLE_DATE": scheduled.date(),
                "BOUNDED_WORKSPACE_ID": workspace.id,
                "BOUNDED_OWNER_ID": owner.id,
            }
        )


async def collect() -> int:
    workspace_id = os.environ["BOUNDED_WORKSPACE_ID"]
    deadline = asyncio.get_running_loop().time() + int(
        os.environ.get("AUTOMATION_BOUNDED_EXECUTION_TIMEOUT_SECONDS", "900")
    )
    terminal = {
        "completed",
        "completed_with_errors",
        "failed",
        "needs_operator_review",
        "cancelled",
        "missed",
    }
    run = None
    async with get_async_session_maker()() as session:
        while asyncio.get_running_loop().time() < deadline:
            run = await session.scalar(
                select(AutomationRun)
                .where(AutomationRun.workspace_id == workspace_id)
                .order_by(AutomationRun.created_at.desc())
            )
            if run is not None and run.status in terminal:
                break
            await asyncio.sleep(2)
            await session.rollback()
        if run is None:
            print("RUN_STATUS=not_created")
            return 1
        items = list(
            await session.scalars(
                select(AutomationRunItem).where(AutomationRunItem.run_id == run.id)
            )
        )
        reservations = list(
            await session.scalars(
                select(AutomationAIUsageReservation).where(
                    AutomationAIUsageReservation.run_id == run.id
                )
            )
        )
        queue_items = list(
            await session.scalars(
                select(QueueItem).where(
                    QueueItem.workspace_id == workspace_id,
                    QueueItem.automation_owned.is_(True),
                )
            )
        )
        attempts = list(
            await session.scalars(
                select(QueuePublishAttempt)
                .join(QueueItem, QueuePublishAttempt.queue_id == QueueItem.id)
                .where(QueueItem.workspace_id == workspace_id)
            )
        )
        url_lengths = [
            len(item.affiliate_url_snapshot)
            for item in items
            if item.affiliate_url_snapshot
        ]
        actual_tokens = [
            r.actual_total_tokens
            for r in reservations
            if r.actual_total_tokens is not None
        ]
        bounded_counts = {
            "discovery_requests": run.discovery_request_count,
            "selected": run.selected_count,
            "generated": run.generated_count,
            "queued": run.queued_count,
            "reservations": len(reservations),
            "queue_items": len(queue_items),
            "publish_attempts": len(attempts),
        }
        if any(value > 1 for value in bounded_counts.values()):
            print("BOUNDED_ASSERTION=failed_count_limit")
            print(f"BOUNDED_COUNTS={json.dumps(bounded_counts, sort_keys=True)}")
            return 1
        if any(item.generation_state == "uncertain" for item in items):
            print("BOUNDED_ASSERTION=ambiguous_ai_outcome")
            return 1
        if any(attempt.status in {"started", "ambiguous"} for attempt in attempts):
            print("BOUNDED_ASSERTION=ambiguous_telegram_outcome")
            return 1
        payload = {
            "RUN_ID": str(run.id),
            "RUN_STATUS": run.status,
            "RUN_COUNTS": json.dumps(
                {
                    "selected": run.selected_count,
                    "generated": run.generated_count,
                    "queued": run.queued_count,
                    "failed": run.failed_count,
                    "discovery_requests": run.discovery_request_count,
                },
                sort_keys=True,
            ),
            "AI_RESERVATIONS": len(reservations),
            "AI_ACTUAL_TOTAL_TOKENS": sum(actual_tokens) if actual_tokens else 0,
            "AFFILIATE_URL_COUNT": len(url_lengths),
            "QUEUE_COUNT": len(queue_items),
            "PUBLISH_ATTEMPT_COUNT": len(attempts),
            "TELEGRAM_MESSAGE_IDS": ",".join(
                str(attempt.provider_message_id)
                for attempt in attempts
                if attempt.provider_message_id is not None
            ),
        }
        _output(payload)
        return 0 if run.status in {"completed", "completed_with_errors"} else 1


async def cleanup() -> None:
    workspace_id = os.environ["BOUNDED_WORKSPACE_ID"]
    owner_id = os.environ["BOUNDED_OWNER_ID"]
    async with get_async_session_maker()() as session:
        owner = await session.get(User, owner_id)
        await AutomationActivationService(session).disable(
            owner,
            workspace_id,
            AutomationActivationRequest(
                expected_policy_revision=1,
                reason="Protected bounded live cycle cleanup",
                idempotency_key=f"gha-live-disable:{uuid4()}",
            ),
        )
    print("CLEANUP_ACTIVATION=inactive")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("prepare", "collect", "cleanup"))
    args = parser.parse_args()
    result = {"prepare": prepare, "collect": collect, "cleanup": cleanup}[args.command]()
    exit_code = asyncio.run(result)
    if isinstance(exit_code, int):
        raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
