from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.automation_activation import AutomationControlAudit
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.models.automation_policy import AutomationPolicy
from app.models.channel import TelegramChannel
from app.models.queue import QueueItem, QueuePublishAttempt
from app.schemas.automation_operations import (
    AutomationPilotConfigureRequest,
    AutomationPilotValidationRead,
)
from app.services.automation_execution_gate import (
    arm_pilot_execution,
    automation_execution_available,
    revoke_pilot_execution,
)
from app.services.automation_pilot import (
    PILOT_END_LOCAL_TIME,
    PILOT_INTERVAL_MINUTES,
    PILOT_MAX_AI_ATTEMPTS,
    PILOT_MAX_DISCOVERY_REQUESTS,
    PILOT_MAX_SLOTS,
    PILOT_SLOTS,
    PILOT_START_LOCAL_TIME,
    PILOT_TIMEZONE,
    PILOT_TOKEN_LIMIT,
    AutomationPilotService,
)
from app.services.automation_scheduling import resolve_local_time, resolve_timezone
from app.services.exceptions import ConflictError, NotFoundError, ValidationError

OWNER_COST_LIMITS = {
    "max_slots": PILOT_MAX_SLOTS,
    "max_discovery_requests": PILOT_MAX_DISCOVERY_REQUESTS,
    "max_ai_attempts": PILOT_MAX_AI_ATTEMPTS,
    "max_ai_tokens_per_attempt": PILOT_TOKEN_LIMIT,
    "max_total_ai_tokens": PILOT_TOKEN_LIMIT * PILOT_MAX_AI_ATTEMPTS,
    "max_publication_attempts": PILOT_MAX_SLOTS,
    "external_retries": 0,
}


def owner_cost_authorization_is_valid(pilot: AutomationPilot) -> bool:
    """Return true only for the exact bounded owner-cost authorization."""
    if pilot.eligibility_mode != "owner_cost_acceptance":
        return False
    if not pilot.cost_authorized_by_id or not pilot.cost_authorized_at:
        return False
    if not (pilot.cost_authorization_note or "").strip():
        return False
    if pilot.cost_authorization_limits != OWNER_COST_LIMITS:
        return False
    expected_hash = AutomationPilotLifecycleService._authorization_hash(
        workspace_id=pilot.workspace_id,
        policy_id=pilot.policy_id,
        telegram_channel_id=pilot.telegram_channel_id,
        start_date=pilot.start_date,
        eligibility_mode=pilot.eligibility_mode,
    )
    return pilot.cost_authorization_hash == expected_hash


class AutomationPilotLifecycleService:
    """Owner-controlled pilot lifecycle without host-level privileges."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _lock_pilot(self, pilot_id: UUID) -> AutomationPilot:
        locked = await self.session.scalar(
            select(AutomationPilot)
            .options(selectinload(AutomationPilot.slots))
            .where(AutomationPilot.id == pilot_id)
            .with_for_update()
        )
        if locked is None:
            raise NotFoundError("Automation pilot not found")
        return locked

    @staticmethod
    def _authorization_hash(
        *,
        workspace_id: UUID,
        policy_id: UUID,
        telegram_channel_id: UUID,
        start_date: date,
        eligibility_mode: str,
    ) -> str:
        payload = {
            "workspace_id": str(workspace_id),
            "policy_id": str(policy_id),
            "telegram_channel_id": str(telegram_channel_id),
            "start_date": start_date.isoformat(),
            "eligibility_mode": eligibility_mode,
            "limits": OWNER_COST_LIMITS,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    async def _idempotent_pilot(self, action: str, workspace_id: UUID, key: str | None):
        if not key:
            return None
        audit = await self.session.scalar(
            select(AutomationControlAudit).where(
                AutomationControlAudit.workspace_id == workspace_id,
                AutomationControlAudit.action == action,
                AutomationControlAudit.idempotency_key == key,
            )
        )
        if audit is None or audit.target_id is None:
            return None
        pilot = await self.session.get(AutomationPilot, audit.target_id)
        if pilot is None:
            raise ConflictError("Pilot idempotency record points to a missing pilot")
        return pilot

    async def _audit(
        self,
        *,
        pilot: AutomationPilot,
        actor_id: UUID,
        action: str,
        before: str,
        after: str,
        reason: str,
        idempotency_key: str | None,
    ) -> None:
        self.session.add(
            AutomationControlAudit(
                workspace_id=pilot.workspace_id,
                actor_id=actor_id,
                action=action,
                target_id=pilot.id,
                occurred_at=datetime.now(UTC),
                outcome="succeeded",
                reason=reason.strip(),
                before_state=before,
                after_state=after,
                logical_key=f"{action}:{pilot.id}:{idempotency_key or uuid4()}",
                idempotency_key=idempotency_key,
            )
        )

    async def _load_policy_and_destination(
        self, workspace_id: UUID, payload: AutomationPilotConfigureRequest
    ) -> tuple[AutomationPolicy, TelegramChannel]:
        policy = await self.session.scalar(
            select(AutomationPolicy)
            .where(
                AutomationPolicy.id == payload.policy_id,
                AutomationPolicy.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        if policy is None:
            raise NotFoundError("Automation policy not found in this workspace")
        channel = await self.session.scalar(
            select(TelegramChannel).where(
                TelegramChannel.id == payload.telegram_channel_id,
                TelegramChannel.workspace_id == workspace_id,
            )
        )
        if channel is None:
            raise NotFoundError("Telegram destination not found in this workspace")
        if policy.provider != "telegram" or policy.telegram_channel_id != channel.id:
            raise ValidationError("Pilot policy and Telegram destination must match")
        return policy, channel

    async def configure(
        self,
        *,
        actor_id: UUID,
        workspace_id: UUID,
        payload: AutomationPilotConfigureRequest,
        now_utc: datetime | None = None,
    ) -> AutomationPilot:
        existing = await self._idempotent_pilot(
            "pilot_configure", workspace_id, payload.idempotency_key
        )
        if existing is not None:
            return existing
        policy, channel = await self._load_policy_and_destination(workspace_id, payload)
        current = now_utc or datetime.now(UTC)
        timezone = resolve_timezone(PILOT_TIMEZONE)
        starts_at = resolve_local_time(
            datetime.combine(payload.start_date, PILOT_START_LOCAL_TIME), timezone
        ).astimezone(UTC)
        expires_at = resolve_local_time(
            datetime.combine(payload.start_date, PILOT_END_LOCAL_TIME), timezone
        ).astimezone(UTC)
        if starts_at <= current.astimezone(UTC):
            raise ValidationError("Pilot start must be in the future")
        if payload.eligibility_mode == "owner_cost_acceptance" and not (
            payload.cost_authorization_note or ""
        ).strip():
            raise ValidationError("Owner cost acceptance requires a reason")

        pilot = await self.session.scalar(
            select(AutomationPilot)
            .options(selectinload(AutomationPilot.slots))
            .where(AutomationPilot.workspace_id == workspace_id)
            .order_by(AutomationPilot.created_at.desc(), AutomationPilot.id.desc())
            .with_for_update()
            .limit(1)
        )
        was_new = pilot is None
        if pilot is not None and pilot.lifecycle_state not in {"configured", "closed"}:
            raise ConflictError("An existing pilot is already armed or running")
        if pilot is not None and pilot.status not in {"inactive", "closed", "cancelled"}:
            raise ConflictError("An existing pilot is not eligible for configuration")

        authorization_hash = self._authorization_hash(
            workspace_id=workspace_id,
            policy_id=policy.id,
            telegram_channel_id=channel.id,
            start_date=payload.start_date,
            eligibility_mode=payload.eligibility_mode,
        )
        if pilot is None or pilot.status in {"closed", "cancelled"}:
            if pilot is not None:
                raise ConflictError("A historical pilot cannot be overwritten")
            pilot = await AutomationPilotService(self.session).create(
                workspace_id=workspace_id,
                policy_id=policy.id,
                telegram_channel_id=channel.id,
                start_date=payload.start_date,
                end_date=payload.start_date,
            )
        else:
            for slot in list(pilot.slots):
                await self.session.delete(slot)
            await self.session.flush()
            pilot.policy_id = policy.id
            pilot.telegram_channel_id = channel.id
            pilot.start_date = payload.start_date
            pilot.end_date = payload.start_date
            pilot.starts_at = starts_at
            pilot.expires_at = expires_at
            await self.session.flush()
            await self._materialize_slots(pilot, timezone)

        pilot.lifecycle_state = "configured"
        pilot.status = "inactive"
        pilot.eligibility_mode = payload.eligibility_mode
        if payload.eligibility_mode == "owner_cost_acceptance":
            pilot.cost_authorized_by_id = actor_id
            pilot.cost_authorized_at = current
            pilot.cost_authorized_limits = dict(OWNER_COST_LIMITS)
            pilot.cost_authorization_note = (payload.cost_authorization_note or "").strip()
            pilot.cost_authorization_hash = authorization_hash
        else:
            pilot.cost_authorized_by_id = None
            pilot.cost_authorized_at = None
            pilot.cost_authorized_limits = None
            pilot.cost_authorization_note = None
            pilot.cost_authorization_hash = None
        pilot.activated_at = None
        pilot.closed_at = None
        pilot.closeout_reason = None
        await self.session.flush()
        await self._audit(
            pilot=pilot,
            actor_id=actor_id,
            action="pilot_configure",
            before="none" if was_new else "configured",
            after="configured",
            reason=payload.cost_authorization_note or "Pilot configured",
            idempotency_key=payload.idempotency_key,
        )
        await self.session.commit()
        return pilot

    async def _materialize_slots(self, pilot: AutomationPilot, timezone: Any) -> None:
        for index in range(PILOT_MAX_SLOTS):
            local_time = (
                datetime.combine(date.min, PILOT_START_LOCAL_TIME)
                + timedelta(minutes=index * PILOT_INTERVAL_MINUTES)
            ).time()
            scheduled_for = resolve_local_time(
                datetime.combine(pilot.start_date, local_time), timezone
            ).astimezone(UTC)
            self.session.add(
                AutomationPilotSlot(
                    pilot_id=pilot.id,
                    slot_key=f"{pilot.start_date.isoformat()}T{local_time.strftime('%H:%M')}",
                    local_date=pilot.start_date,
                    local_time=local_time,
                    scheduled_for=scheduled_for,
                    status="scheduled",
                )
            )
        await self.session.flush()

    async def validate(self, pilot: AutomationPilot) -> AutomationPilotValidationRead:
        blockers: list[str] = []
        warnings: list[str] = []
        settings = get_settings()
        policy = await self.session.get(AutomationPolicy, pilot.policy_id)
        channel = await self.session.get(TelegramChannel, pilot.telegram_channel_id)
        if policy is None or policy.workspace_id != pilot.workspace_id:
            blockers.append("pilot_policy_missing")
        elif not policy.enabled:
            blockers.append("automation_policy_disabled")
        elif not (
            policy.provider == "telegram"
            and policy.telegram_channel_id == pilot.telegram_channel_id
            and policy.frequency == "daily"
            and policy.preferred_time_local.hour == 6
            and policy.preferred_time_local.minute == 0
            and policy.products_per_run == 1
            and policy.posts_per_day == 8
            and policy.ai_provider == "gemini"
            and policy.content_language == "ar"
        ):
            blockers.append("pilot_policy_does_not_match_contract")
        if channel is None or not channel.is_active or not channel.can_post_messages:
            blockers.append("telegram_destination_not_ready")
        if (
            pilot.timezone != PILOT_TIMEZONE
            or pilot.start_date != pilot.end_date
            or pilot.max_slots != PILOT_MAX_SLOTS
            or pilot.max_daily_publications != PILOT_MAX_SLOTS
            or pilot.max_total_publications != PILOT_MAX_SLOTS
            or pilot.max_total_runs != PILOT_MAX_SLOTS
            or pilot.max_discovery_requests != PILOT_MAX_DISCOVERY_REQUESTS
            or pilot.max_ai_attempts != PILOT_MAX_AI_ATTEMPTS
            or pilot.max_products_per_slot != 1
            or pilot.max_ai_tokens_per_attempt != PILOT_TOKEN_LIMIT
            or pilot.max_daily_ai_tokens != PILOT_TOKEN_LIMIT * PILOT_MAX_AI_ATTEMPTS
            or pilot.max_total_ai_tokens != PILOT_TOKEN_LIMIT * PILOT_MAX_AI_ATTEMPTS
            or pilot.duplicate_window_days != 7
        ):
            blockers.append("pilot_limits_do_not_match_contract")
        expected_slot_times = set(PILOT_SLOTS)
        actual_slot_times = {slot.local_time for slot in pilot.slots}
        if (
            len(pilot.slots) != PILOT_MAX_SLOTS
            or actual_slot_times != expected_slot_times
            or any(slot.status != "scheduled" for slot in pilot.slots)
        ):
            blockers.append("pilot_slots_do_not_match_contract")
        if pilot.starts_at <= datetime.now(UTC):
            blockers.append("pilot_start_must_be_in_the_future")
        if pilot.eligibility_mode == "owner_cost_acceptance":
            if not owner_cost_authorization_is_valid(pilot):
                blockers.append("owner_cost_authorization_invalid")
        elif pilot.eligibility_mode == "verified_free_tier" and (
            not settings.automation_pilot_ai_free_tier_verified
            or not (
            settings.automation_pilot_ai_free_tier_evidence_ref or ""
            ).strip()
        ):
            blockers.append("free_tier_evidence_unavailable")
        else:
            blockers.append("eligibility_mode_invalid")
        if (
            not settings.automation_pilot_ai_monitored_budget_enabled
            or not settings.automation_ai_budget_enabled
        ):
            blockers.append("ai_budget_enforcement_unavailable")
        if not settings.automation_bounded_mode_enabled:
            blockers.append("bounded_mode_unavailable")
        if (
            settings.aliexpress_max_retries != 0
            or settings.telegram_max_retries != 0
            or settings.ai_max_attempts != 1
        ):
            blockers.append("external_retry_policy_invalid")
        uncertain_attempts = await self.session.scalar(
            select(func.count(QueuePublishAttempt.id))
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(
                QueueItem.workspace_id == pilot.workspace_id,
                QueuePublishAttempt.status.in_(("started", "ambiguous")),
            )
        )
        if uncertain_attempts:
            blockers.append("uncertain_publication_exists")
        pending_reservations = await self.session.scalar(
            select(func.count(AutomationAIUsageReservation.id)).where(
                AutomationAIUsageReservation.workspace_id == pilot.workspace_id,
                AutomationAIUsageReservation.status.in_(("reserved", "submitted", "uncertain")),
            )
        )
        if pending_reservations:
            blockers.append("unresolved_ai_reservation_exists")
        if not automation_execution_available(settings):
            warnings.append("host_execution_controls_are_not_armed")
        if pilot.lifecycle_state == "configured" and pilot.status != "inactive":
            blockers.append("pilot_state_is_not_eligible")
        elif pilot.lifecycle_state == "armed" and pilot.status != "active":
            blockers.append("pilot_state_is_not_eligible")
        elif pilot.lifecycle_state not in {"configured", "armed"}:
            blockers.append("pilot_state_is_not_eligible")
        return AutomationPilotValidationRead(
            valid=not blockers,
            blockers=blockers,
            warnings=warnings,
            eligibility_mode=pilot.eligibility_mode,
            host_execution_controls_ready=automation_execution_available(settings),
        )

    async def arm(
        self, *, actor_id: UUID, pilot: AutomationPilot, reason: str, idempotency_key: str | None
    ) -> AutomationPilot:
        existing = await self._idempotent_pilot("pilot_arm", pilot.workspace_id, idempotency_key)
        if existing is not None:
            return existing
        pilot = await self._lock_pilot(pilot.id)
        validation = await self.validate(pilot)
        if not validation.valid:
            raise ValidationError("Pilot cannot be armed: " + ", ".join(validation.blockers))
        if not validation.host_execution_controls_ready:
            raise ValidationError(
                "Protected host execution controls must be armed before pilot activation"
            )
        before = pilot.lifecycle_state
        pilot.status = "active"
        pilot.lifecycle_state = "armed"
        pilot.activated_at = datetime.now(UTC)
        policy = await self.session.get(AutomationPolicy, pilot.policy_id)
        if policy is None or not await arm_pilot_execution(
            pilot, policy_revision=policy.revision
        ):
            await self.session.rollback()
            raise ValidationError("The scoped pilot execution latch is not ready")
        await self._audit(
            pilot=pilot,
            actor_id=actor_id,
            action="pilot_arm",
            before=before,
            after="armed",
            reason=reason,
            idempotency_key=idempotency_key,
        )
        await self.session.commit()
        return pilot

    async def cancel(
        self, *, actor_id: UUID, pilot: AutomationPilot, reason: str, idempotency_key: str | None
    ) -> AutomationPilot:
        existing = await self._idempotent_pilot("pilot_cancel", pilot.workspace_id, idempotency_key)
        if existing is not None:
            return existing
        pilot = await self._lock_pilot(pilot.id)
        if pilot.status == "active" and pilot.starts_at <= datetime.now(UTC):
            raise ConflictError("A started pilot requires emergency stop, not cancellation")
        if pilot.lifecycle_state not in {"configured", "armed"}:
            raise ConflictError("Only a configured or armed pilot can be cancelled")
        before = pilot.lifecycle_state
        pilot.status = "cancelled"
        pilot.lifecycle_state = "closed"
        pilot.closed_at = datetime.now(UTC)
        pilot.closeout_reason = "operator_cancelled"
        if not await revoke_pilot_execution(pilot.id):
            await self.session.rollback()
            raise ValidationError("Pilot execution latch could not be revoked")
        await self.session.execute(
            AutomationPilotSlot.__table__.update()
            .where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.status == "scheduled",
            )
            .values(
                status="cancelled",
                closeout_reason="operator_cancelled",
                completed_at=pilot.closed_at,
            )
        )
        await self._audit(
            pilot=pilot,
            actor_id=actor_id,
            action="pilot_cancel",
            before=before,
            after="closed",
            reason=reason,
            idempotency_key=idempotency_key,
        )
        await self.session.commit()
        return pilot

    async def emergency_stop(
        self, *, actor_id: UUID, pilot: AutomationPilot, reason: str, idempotency_key: str | None
    ) -> AutomationPilot:
        existing = await self._idempotent_pilot(
            "pilot_emergency_stop", pilot.workspace_id, idempotency_key
        )
        if existing is not None:
            return existing
        pilot = await self._lock_pilot(pilot.id)
        before = pilot.lifecycle_state
        pilot.status = "closing"
        pilot.lifecycle_state = "stopping"
        pilot.closeout_reason = "emergency_stop_requested"
        now = datetime.now(UTC)
        await self.session.execute(
            AutomationPilotSlot.__table__.update()
            .where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.status == "scheduled",
            )
            .values(status="cancelled", closeout_reason="emergency_stop", completed_at=now)
        )
        active_slots = await self.session.scalar(
            select(func.count(AutomationPilotSlot.id)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.status.in_(("claimed", "running")),
            )
        )
        if not active_slots:
            pilot.status = "closed"
            pilot.lifecycle_state = "closed"
            pilot.closed_at = now
        if not await revoke_pilot_execution(pilot.id):
            await self.session.rollback()
            raise ValidationError("Pilot execution latch could not be revoked")
        await self._audit(
            pilot=pilot,
            actor_id=actor_id,
            action="pilot_emergency_stop",
            before=before,
            after=pilot.lifecycle_state,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        await self.session.commit()
        return pilot

    async def closeout(
        self, *, actor_id: UUID, pilot: AutomationPilot, reason: str, idempotency_key: str | None
    ) -> AutomationPilot:
        existing = await self._idempotent_pilot(
            "pilot_closeout", pilot.workspace_id, idempotency_key
        )
        if existing is not None:
            return existing
        pilot = await self._lock_pilot(pilot.id)
        if pilot.status == "closed":
            if not await revoke_pilot_execution(pilot.id):
                raise ValidationError("Pilot execution latch could not be revoked")
            return pilot
        now = datetime.now(UTC)
        if pilot.status not in {"active", "closing"} or now < pilot.expires_at:
            raise ConflictError("Pilot closeout is available only after the pilot window expires")
        before = pilot.lifecycle_state
        changed = await AutomationPilotService(self.session).close_expired(pilot, now=now)
        if not changed:
            raise ConflictError("Pilot is not eligible for closeout")
        if not await revoke_pilot_execution(pilot.id):
            await self.session.rollback()
            raise ValidationError("Pilot execution latch could not be revoked")
        await self._audit(
            pilot=pilot,
            actor_id=actor_id,
            action="pilot_closeout",
            before=before,
            after="closed",
            reason=reason,
            idempotency_key=idempotency_key,
        )
        await self.session.commit()
        return pilot
