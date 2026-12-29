from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.services.automation_scheduling import SchedulingError, resolve_local_time, resolve_timezone

PILOT_TIMEZONE = "Asia/Jerusalem"
PILOT_DURATION_HOURS = 12
PILOT_START_LOCAL_TIME = time(6, 0)
PILOT_END_LOCAL_TIME = time(18, 0)
PILOT_INTERVAL_MINUTES = 90
PILOT_SLOTS = tuple(
    (
        datetime.combine(date.min, PILOT_START_LOCAL_TIME)
        + timedelta(minutes=index * PILOT_INTERVAL_MINUTES)
    ).time()
    for index in range(8)
)
PILOT_MAX_SLOTS = 8
PILOT_DAILY_PUBLICATIONS = 8
PILOT_TOTAL_PUBLICATIONS = 8
PILOT_MAX_TOTAL_RUNS = 8
PILOT_MAX_DISCOVERY_REQUESTS = 8
PILOT_MAX_AI_ATTEMPTS = 8
PILOT_MAX_PRODUCTS_PER_SLOT = 1
PILOT_TOKEN_LIMIT = 6000
PILOT_DAILY_TOKEN_LIMIT = PILOT_TOKEN_LIMIT * PILOT_MAX_AI_ATTEMPTS
PILOT_TOTAL_TOKEN_LIMIT = PILOT_DAILY_TOKEN_LIMIT
PILOT_DISPATCH_GRACE_MINUTES = 5


class AutomationPilotError(ValueError):
    pass


class AutomationPilotService:
    """Small durable ledger used by the explicitly bounded pilot mode."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        workspace_id: UUID,
        policy_id: UUID,
        telegram_channel_id: UUID,
        start_date: date,
        end_date: date,
    ) -> AutomationPilot:
        if end_date != start_date:
            raise AutomationPilotError("Pilot date must be one calendar date")
        try:
            timezone = resolve_timezone(PILOT_TIMEZONE)
        except SchedulingError as exc:
            raise AutomationPilotError("Pilot timezone is not available") from exc
        overlapping = await self.session.scalar(
            select(AutomationPilot.id).where(
                AutomationPilot.workspace_id == workspace_id,
                AutomationPilot.status.in_(("inactive", "active", "closing")),
                AutomationPilot.start_date <= end_date,
                AutomationPilot.end_date >= start_date,
            )
        )
        if overlapping is not None:
            raise AutomationPilotError("An overlapping pilot already exists for this workspace")

        starts_at = resolve_local_time(
            datetime.combine(start_date, PILOT_START_LOCAL_TIME), timezone
        ).astimezone(UTC)
        expires_at = resolve_local_time(
            datetime.combine(start_date, PILOT_END_LOCAL_TIME), timezone
        ).astimezone(UTC)
        pilot = AutomationPilot(
            id=uuid4(),
            workspace_id=workspace_id,
            policy_id=policy_id,
            telegram_channel_id=telegram_channel_id,
            start_date=start_date,
            end_date=end_date,
            timezone=PILOT_TIMEZONE,
            starts_at=starts_at,
            expires_at=expires_at,
            status="inactive",
            max_slots=PILOT_MAX_SLOTS,
            max_daily_publications=PILOT_DAILY_PUBLICATIONS,
            max_total_publications=PILOT_TOTAL_PUBLICATIONS,
            max_total_runs=PILOT_MAX_TOTAL_RUNS,
            max_discovery_requests=PILOT_MAX_DISCOVERY_REQUESTS,
            max_ai_attempts=PILOT_MAX_AI_ATTEMPTS,
            max_products_per_slot=PILOT_MAX_PRODUCTS_PER_SLOT,
            max_ai_tokens_per_attempt=PILOT_TOKEN_LIMIT,
            max_daily_ai_tokens=PILOT_DAILY_TOKEN_LIMIT,
            max_total_ai_tokens=PILOT_TOTAL_TOKEN_LIMIT,
            duplicate_window_days=7,
        )
        self.session.add(pilot)
        await self.session.flush()
        for local_time in PILOT_SLOTS:
            scheduled_for = resolve_local_time(
                datetime.combine(start_date, local_time), timezone
            ).astimezone(UTC)
            self.session.add(
                AutomationPilotSlot(
                    id=uuid4(),
                    pilot_id=pilot.id,
                    slot_key=f"{start_date.isoformat()}T{local_time.strftime('%H:%M')}",
                    local_date=start_date,
                    local_time=local_time,
                    scheduled_for=scheduled_for,
                    status="scheduled",
                )
            )
        await self.session.flush()
        return pilot

    async def get_active(
        self, pilot_id: UUID, *, for_update: bool = False
    ) -> AutomationPilot | None:
        statement = select(AutomationPilot).where(
            AutomationPilot.id == pilot_id,
            AutomationPilot.status == "active",
        )
        if for_update:
            statement = statement.with_for_update()
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def close_expired(
        self,
        pilot: AutomationPilot,
        *,
        now: datetime,
        revoke_execution: Callable[[UUID], Awaitable[bool]] | None = None,
    ) -> bool:
        if pilot.status not in {"active", "closing"} or now < pilot.expires_at:
            return False
        pilot.status = "closed"
        pilot.lifecycle_state = "closed"
        pilot.closed_at = now
        pilot.closeout_reason = "expired"
        await self.session.execute(
            update(AutomationPilotSlot)
            .where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.status == "scheduled",
            )
            .values(status="cancelled", closeout_reason="pilot_expired", completed_at=now)
        )
        if revoke_execution is not None and not await revoke_execution(pilot.id):
            raise AutomationPilotError("Pilot execution latch could not be revoked")
        return True

    async def claim_due_slot(
        self,
        pilot_id: UUID,
        *,
        now: datetime,
        recovery_minutes: int = 120,
        revoke_execution: Callable[[UUID], Awaitable[bool]] | None = None,
    ) -> AutomationPilotSlot | None:
        pilot = await self.get_active(pilot_id, for_update=True)
        if pilot is None:
            return None
        if await self.close_expired(pilot, now=now, revoke_execution=revoke_execution):
            await self.session.flush()
            return None
        slots = (
            (
                await self.session.execute(
                    select(AutomationPilotSlot)
                    .where(
                        AutomationPilotSlot.pilot_id == pilot.id,
                        AutomationPilotSlot.status == "scheduled",
                        AutomationPilotSlot.scheduled_for <= now,
                    )
                    .order_by(AutomationPilotSlot.scheduled_for, AutomationPilotSlot.id)
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        for slot in slots:
            if now - slot.scheduled_for > timedelta(minutes=recovery_minutes):
                slot.status = "missed"
                slot.completed_at = now
                slot.closeout_reason = "missed_slot"
                continue
            slot.status = "claimed"
            slot.claimed_at = now
            pilot.lifecycle_state = "running"
            await self.session.flush()
            return slot
        return None

    async def _locked_slot(self, slot_id: UUID) -> tuple[AutomationPilot, AutomationPilotSlot]:
        slot = await self.session.get(AutomationPilotSlot, slot_id)
        if slot is None:
            raise AutomationPilotError("Pilot slot not found")
        pilot = (
            await self.session.execute(
                select(AutomationPilot).where(AutomationPilot.id == slot.pilot_id).with_for_update()
            )
        ).scalar_one()
        slot = (
            await self.session.execute(
                select(AutomationPilotSlot)
                .where(AutomationPilotSlot.id == slot_id)
                .with_for_update()
            )
        ).scalar_one()
        if pilot.status != "active" or slot.status not in {"claimed", "running"}:
            raise AutomationPilotError("Pilot slot is no longer eligible")
        return pilot, slot

    async def reserve_discovery(self, slot_id: UUID) -> None:
        pilot, slot = await self._locked_slot(slot_id)
        count = await self.session.scalar(
            select(func.count(AutomationPilotSlot.id)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.discovery_request_reserved.is_(True),
            )
        )
        if slot.discovery_request_reserved or int(count or 0) >= pilot.max_discovery_requests:
            raise AutomationPilotError("Pilot discovery request limit reached")
        slot.discovery_request_reserved = True
        await self.session.flush()

    async def reserve_ai(self, slot_id: UUID, *, tokens: int = PILOT_TOKEN_LIMIT) -> None:
        if tokens != PILOT_TOKEN_LIMIT:
            raise AutomationPilotError("Pilot AI reservation must be exactly 6000 tokens")
        pilot, slot = await self._locked_slot(slot_id)
        if slot.ai_attempt_reserved:
            raise AutomationPilotError("Pilot AI attempt already reserved")
        total = await self.session.scalar(
            select(func.coalesce(func.sum(AutomationPilotSlot.ai_reserved_tokens), 0)).where(
                AutomationPilotSlot.pilot_id == pilot.id
            )
        )
        daily = await self.session.scalar(
            select(func.coalesce(func.sum(AutomationPilotSlot.ai_reserved_tokens), 0)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.local_date == slot.local_date,
            )
        )
        attempts = await self.session.scalar(
            select(func.count(AutomationPilotSlot.id)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.ai_attempt_reserved.is_(True),
            )
        )
        if (
            int(attempts or 0) >= pilot.max_ai_attempts
            or int(total or 0) + tokens > pilot.max_total_ai_tokens
            or int(daily or 0) + tokens > pilot.max_daily_ai_tokens
        ):
            raise AutomationPilotError("Pilot AI budget exhausted")
        slot.ai_attempt_reserved = True
        slot.ai_reserved_tokens = tokens
        await self.session.flush()

    async def reserve_publication(self, slot_id: UUID) -> None:
        pilot, slot = await self._locked_slot(slot_id)
        if slot.publication_attempt_reserved:
            raise AutomationPilotError("Pilot publication already reserved")
        total = await self.session.scalar(
            select(func.count(AutomationPilotSlot.id)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.publication_attempt_reserved.is_(True),
            )
        )
        daily = await self.session.scalar(
            select(func.count(AutomationPilotSlot.id)).where(
                AutomationPilotSlot.pilot_id == pilot.id,
                AutomationPilotSlot.local_date == slot.local_date,
                AutomationPilotSlot.publication_attempt_reserved.is_(True),
            )
        )
        if (
            int(total or 0) >= pilot.max_total_publications
            or int(daily or 0) >= pilot.max_daily_publications
        ):
            raise AutomationPilotError("Pilot publication limit reached")
        slot.publication_attempt_reserved = True
        await self.session.flush()

    async def finish_slot(
        self,
        slot_id: UUID,
        *,
        status: str,
        now: datetime,
        reason: str | None = None,
        revoke_execution: Callable[[UUID], Awaitable[bool]] | None = None,
    ) -> None:
        if status not in {"completed", "failed", "uncertain", "cancelled"}:
            raise AutomationPilotError("Invalid pilot slot terminal status")
        slot = await self.session.get(AutomationPilotSlot, slot_id)
        if slot is not None:
            pilot = (
                await self.session.execute(
                    select(AutomationPilot)
                    .where(AutomationPilot.id == slot.pilot_id)
                    .with_for_update()
                )
            ).scalar_one()
            slot = (
                await self.session.execute(
                    select(AutomationPilotSlot)
                    .where(AutomationPilotSlot.id == slot_id)
                    .with_for_update()
                )
            ).scalar_one()
            slot.status = status
            slot.completed_at = now
            slot.closeout_reason = reason
            publication_count = await self.session.scalar(
                select(func.count(AutomationPilotSlot.id)).where(
                    AutomationPilotSlot.pilot_id == pilot.id,
                    AutomationPilotSlot.publication_attempt_reserved.is_(True),
                )
            )
            remaining = await self.session.scalar(
                select(func.count(AutomationPilotSlot.id)).where(
                    AutomationPilotSlot.pilot_id == pilot.id,
                    AutomationPilotSlot.status == "scheduled",
                )
            )
            if (
                int(publication_count or 0) >= pilot.max_total_publications
                or int(remaining or 0) == 0
            ):
                pilot.status = "closed"
                pilot.lifecycle_state = "closed"
                pilot.closed_at = now
                pilot.closeout_reason = (
                    "capacity_reached"
                    if int(publication_count or 0) >= pilot.max_total_publications
                    else "slots_exhausted"
                )
                await self.session.execute(
                    update(AutomationPilotSlot)
                    .where(
                        AutomationPilotSlot.pilot_id == pilot.id,
                        AutomationPilotSlot.status == "scheduled",
                    )
                    .values(
                        status="cancelled", closeout_reason=pilot.closeout_reason, completed_at=now
                    )
                )
                if revoke_execution is not None and not await revoke_execution(pilot.id):
                    raise AutomationPilotError("Pilot execution latch could not be revoked")
            await self.session.flush()

    async def close_for_reason(
        self,
        pilot_id: UUID,
        *,
        now: datetime,
        reason: str,
        revoke_execution: Callable[[UUID], Awaitable[bool]] | None = None,
    ) -> None:
        pilot = await self.session.scalar(
            select(AutomationPilot).where(AutomationPilot.id == pilot_id).with_for_update()
        )
        if pilot is None or pilot.status not in {"active", "closing"}:
            return
        pilot.status = "closed"
        pilot.lifecycle_state = "closed"
        pilot.closed_at = now
        pilot.closeout_reason = reason
        await self.session.execute(
            update(AutomationPilotSlot)
            .where(
                AutomationPilotSlot.pilot_id == pilot_id, AutomationPilotSlot.status == "scheduled"
            )
            .values(status="cancelled", closeout_reason=reason, completed_at=now)
        )
        if revoke_execution is not None and not await revoke_execution(pilot_id):
            raise AutomationPilotError("Pilot execution latch could not be revoked")
        await self.session.flush()

