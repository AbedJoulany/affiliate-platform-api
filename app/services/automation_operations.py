from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from app.auth.models import User
from app.core.enums import UserRole, WorkspaceMembershipRole
from app.models.automation_operations import (
    AutomationAIReservationReview,
    AutomationOperatorAuditEvent,
)
from app.repositories.automation_operations import AutomationOperationsRepository
from app.repositories.workspace import WorkspaceMembershipRepository
from app.schemas.automation_operations import (
    AutomationAuditEventListResponse,
    AutomationAuditEventQuery,
    AutomationAuditEventRead,
    AutomationBudgetSummary,
    AutomationBudgetUsage,
    AutomationPilotAccountingRead,
    AutomationPilotRead,
    AutomationPilotSlotRead,
    AutomationReservationActionRequest,
    AutomationReservationListResponse,
    AutomationReservationQuery,
    AutomationReservationRead,
    AutomationReservationReviewRequest,
    AutomationRunDetailResponse,
    AutomationRunListResponse,
    AutomationRunQuery,
    AutomationRunRead,
)
from app.services.automation_scheduling import SchedulingError, resolve_timezone
from app.services.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError


class AutomationOperationsService:
    def __init__(self, session) -> None:
        self.repository = AutomationOperationsRepository(session)
        self.memberships = WorkspaceMembershipRepository(session)

    async def _authorize(self, user: User, workspace_id: UUID) -> None:
        if user.role == UserRole.ADMIN:
            return
        membership = await self.memberships.get_membership(workspace_id, user.id)
        if membership is None:
            raise ForbiddenError()
        if membership.role != WorkspaceMembershipRole.OWNER:
            raise ForbiddenError()

    async def list_runs(self, user: User, workspace_id: UUID, query: AutomationRunQuery):
        await self._authorize(user, workspace_id)
        self._validate_date_range(query.created_from, query.created_to)
        runs, total = await self.repository.list_runs(workspace_id, query)
        return AutomationRunListResponse(
            items=[self._run_read(run) for run in runs],
            page=query.page,
            page_size=query.page_size,
            total=total,
        )

    async def get_latest_pilot(self, user: User, workspace_id: UUID) -> AutomationPilotRead:
        await self._authorize(user, workspace_id)
        pilot = await self.repository.get_latest_pilot(workspace_id)
        if pilot is None:
            raise NotFoundError("Automation pilot not found")
        raw_accounting = await self.repository.pilot_accounting(workspace_id, pilot.id)
        accounting = AutomationPilotAccountingRead(
            publication_attempts=raw_accounting["publication_attempts"],
            confirmed_publications=raw_accounting["confirmed_publications"],
            daily_publication_attempts=raw_accounting["daily_publication_attempts"],
            remaining_daily_publications={
                day: max(pilot.max_daily_publications - count, 0)
                for day, count in raw_accounting["daily_publication_attempts"].items()
            },
            remaining_total_publications=max(
                pilot.max_total_publications - raw_accounting["publication_attempts"], 0
            ),
            discovery_attempts=raw_accounting["discovery_attempts"],
            remaining_discovery_requests=max(
                pilot.max_discovery_requests - raw_accounting["discovery_attempts"], 0
            ),
            ai_attempts=raw_accounting["ai_attempts"],
            remaining_ai_attempts=max(pilot.max_ai_attempts - raw_accounting["ai_attempts"], 0),
            reserved_ai_tokens=raw_accounting["reserved_ai_tokens"],
            settled_ai_tokens=raw_accounting["settled_ai_tokens"],
            uncertain_ai_tokens=raw_accounting["uncertain_ai_tokens"],
            remaining_daily_ai_tokens={
                day: max(pilot.max_daily_ai_tokens - tokens, 0)
                for day, tokens in raw_accounting["daily_ai_tokens"].items()
            },
            remaining_total_ai_tokens=max(
                pilot.max_total_ai_tokens - raw_accounting["reserved_ai_tokens"], 0
            ),
        )
        return AutomationPilotRead(
            id=pilot.id,
            workspace_id=pilot.workspace_id,
            policy_id=pilot.policy_id,
            telegram_channel_id=pilot.telegram_channel_id,
            start_date=pilot.start_date,
            end_date=pilot.end_date,
            timezone=pilot.timezone,
            starts_at=pilot.starts_at,
            expires_at=pilot.expires_at,
            status=pilot.status,
            lifecycle_state=pilot.lifecycle_state,
            activated_at=pilot.activated_at,
            closed_at=pilot.closed_at,
            closeout_reason=pilot.closeout_reason,
            eligibility_mode=pilot.eligibility_mode,
            cost_authorized_by_id=pilot.cost_authorized_by_id,
            cost_authorized_at=pilot.cost_authorized_at,
            cost_authorized_limits=pilot.cost_authorized_limits,
            cost_authorization_note=pilot.cost_authorization_note,
            max_slots=pilot.max_slots,
            max_daily_publications=pilot.max_daily_publications,
            max_total_publications=pilot.max_total_publications,
            max_total_runs=pilot.max_total_runs,
            max_discovery_requests=pilot.max_discovery_requests,
            max_ai_attempts=pilot.max_ai_attempts,
            max_products_per_slot=pilot.max_products_per_slot,
            max_ai_tokens_per_attempt=pilot.max_ai_tokens_per_attempt,
            max_daily_ai_tokens=pilot.max_daily_ai_tokens,
            max_total_ai_tokens=pilot.max_total_ai_tokens,
            duplicate_window_days=pilot.duplicate_window_days,
            accounting=accounting,
            slots=[
                AutomationPilotSlotRead(
                    id=slot.id,
                    slot_key=slot.slot_key,
                    local_date=slot.local_date,
                    local_time=slot.local_time.isoformat(),
                    scheduled_for=slot.scheduled_for,
                    status=slot.status,
                    claimed_at=slot.claimed_at,
                    completed_at=slot.completed_at,
                    closeout_reason=slot.closeout_reason,
                    discovery_request_reserved=slot.discovery_request_reserved,
                    ai_attempt_reserved=slot.ai_attempt_reserved,
                    ai_reserved_tokens=slot.ai_reserved_tokens,
                    publication_attempt_reserved=slot.publication_attempt_reserved,
                )
                for slot in sorted(pilot.slots, key=lambda item: (item.scheduled_for, item.id))
            ],
        )

    async def get_run(
        self,
        user: User,
        workspace_id: UUID,
        run_id: UUID,
        *,
        item_page: int = 1,
        item_page_size: int = 25,
    ) -> AutomationRunDetailResponse:
        await self._authorize(user, workspace_id)
        run = await self.repository.get_run(workspace_id, run_id)
        if run is None:
            raise NotFoundError("Automation run not found")
        items, total = await self.repository.list_run_items(
            workspace_id, run_id, page=item_page, page_size=item_page_size
        )
        response = self._run_read(run, items=items)
        response.item_page = item_page
        response.item_page_size = item_page_size
        response.item_total = total
        return AutomationRunDetailResponse.model_validate(response.model_dump())

    async def list_reservations(
        self, user: User, workspace_id: UUID, query: AutomationReservationQuery
    ):
        await self._authorize(user, workspace_id)
        self._validate_date_range(query.created_from, query.created_to)
        reservations, total = await self.repository.list_reservations(workspace_id, query)
        return AutomationReservationListResponse(
            items=[self._reservation_read(item) for item in reservations],
            page=query.page,
            page_size=query.page_size,
            total=total,
        )

    async def get_reservation(self, user: User, workspace_id: UUID, reservation_id: UUID):
        await self._authorize(user, workspace_id)
        item = await self.repository.get_reservation(workspace_id, reservation_id)
        if item is None:
            raise NotFoundError("AI reservation not found")
        return self._reservation_read(item)

    async def release_reservation(
        self,
        user: User,
        workspace_id: UUID,
        reservation_id: UUID,
        payload: AutomationReservationActionRequest,
    ):
        await self._authorize(user, workspace_id)
        reason = self._clean_reason(payload.reason)
        reservation = await self.repository.lock_reservation_for_action(
            workspace_id, reservation_id
        )
        if reservation is None:
            raise NotFoundError("AI reservation not found")
        existing_key = await self._check_idempotency(workspace_id, payload.idempotency_key)
        if existing_key is not None:
            if (
                existing_key.target_reservation_id != reservation_id
                or existing_key.action != "reservation_release"
            ):
                raise ConflictError("idempotency_key_conflict")
            if existing_key.reason != reason:
                raise ConflictError("idempotency_key_conflict")
            return self._reservation_read(reservation)
        if reservation.status == "released":
            existing = await self.repository.get_successful_action(
                workspace_id, reservation_id, "reservation_release"
            )
            if existing is not None:
                return self._reservation_read(reservation)
            raise ConflictError("reservation_already_released")
        if reservation.status != "reserved" or reservation.submitted_at is not None:
            raise ConflictError("reservation_not_releasable")
        now = datetime.now(UTC)
        try:
            reservation.status = "released"
            self.repository.session.add(
                AutomationOperatorAuditEvent(
                    workspace_id=workspace_id,
                    actor_id=user.id,
                    action="reservation_release",
                    target_reservation_id=reservation_id,
                    occurred_at=now,
                    outcome="succeeded",
                    reason=reason,
                    before_status="reserved",
                    after_status="released",
                    logical_key=f"reservation:{reservation_id}:release",
                    idempotency_key=payload.idempotency_key,
                )
            )
            await self._commit_action()
        except Exception:
            await self.repository.session.rollback()
            raise
        refreshed = await self.repository.get_reservation(workspace_id, reservation_id)
        if refreshed is None:
            raise NotFoundError("AI reservation not found")
        return self._reservation_read(refreshed)

    async def review_reservation(
        self,
        user: User,
        workspace_id: UUID,
        reservation_id: UUID,
        payload: AutomationReservationReviewRequest,
    ):
        await self._authorize(user, workspace_id)
        note = self._clean_note(payload.note)
        reservation = await self.repository.lock_reservation_for_action(
            workspace_id, reservation_id
        )
        if reservation is None:
            raise NotFoundError("AI reservation not found")
        existing_key = await self._check_idempotency(workspace_id, payload.idempotency_key)
        if existing_key is not None:
            if (
                existing_key.target_reservation_id != reservation_id
                or existing_key.action != "reservation_review"
            ):
                raise ConflictError("idempotency_key_conflict")
            if reservation.review is None or reservation.review.review_note != note:
                raise ConflictError("idempotency_key_conflict")
            return self._reservation_read(reservation)
        if reservation.review is not None:
            if reservation.review.review_note == note:
                return self._reservation_read(reservation)
            raise ConflictError("reservation_review_conflict")
        if reservation.status != "uncertain":
            raise ConflictError("reservation_not_reviewable")
        now = datetime.now(UTC)
        try:
            reservation.review = AutomationAIReservationReview(
                workspace_id=workspace_id,
                reservation_id=reservation_id,
                reviewed_by_id=user.id,
                reviewed_at=now,
                review_note=note,
            )
            self.repository.session.add(
                AutomationOperatorAuditEvent(
                    workspace_id=workspace_id,
                    actor_id=user.id,
                    action="reservation_review",
                    target_reservation_id=reservation_id,
                    occurred_at=now,
                    outcome="succeeded",
                    reason="operator_review_acknowledged",
                    before_status="uncertain",
                    after_status="uncertain",
                    logical_key=f"reservation:{reservation_id}:review",
                    idempotency_key=payload.idempotency_key,
                )
            )
            await self._commit_action()
        except Exception:
            await self.repository.session.rollback()
            raise
        refreshed = await self.repository.get_reservation(workspace_id, reservation_id)
        if refreshed is None:
            raise NotFoundError("AI reservation not found")
        return self._reservation_read(refreshed)

    async def list_audit_events(
        self, user: User, workspace_id: UUID, query: AutomationAuditEventQuery
    ):
        await self._authorize(user, workspace_id)
        self._validate_date_range(query.created_from, query.created_to)
        events, total = await self.repository.list_audit_events(workspace_id, query)
        return AutomationAuditEventListResponse(
            items=[
                AutomationAuditEventRead(
                    id=event.id,
                    workspace_id=event.workspace_id,
                    actor_id=event.actor_id,
                    action=event.action,
                    target_reservation_id=event.target_reservation_id,
                    occurred_at=event.occurred_at,
                    outcome=event.outcome,
                    reason=event.reason,
                    before_status=event.before_status,
                    after_status=event.after_status,
                    idempotency_key=event.idempotency_key,
                )
                for event in events
            ],
            page=query.page,
            page_size=query.page_size,
            total=total,
        )

    async def _check_idempotency(self, workspace_id: UUID, key: str | None):
        if not key:
            return None
        return await self.repository.get_by_idempotency_key(workspace_id, key)

    async def _commit_action(self) -> None:
        try:
            await self.repository.session.commit()
        except Exception:
            await self.repository.session.rollback()
            raise

    @staticmethod
    def _clean_reason(reason: str) -> str:
        cleaned = reason.strip()
        if not cleaned:
            raise ValidationError("reason must not be blank")
        return cleaned

    @staticmethod
    def _clean_note(note: str | None) -> str | None:
        if note is None:
            return None
        cleaned = note.strip()
        return cleaned or None

    async def budget_summary(self, user: User, workspace_id: UUID) -> AutomationBudgetSummary:
        await self._authorize(user, workspace_id)
        timezone_name = await self.repository.get_workspace_timezone(workspace_id)
        try:
            usage_date = datetime.now(UTC).astimezone(resolve_timezone(timezone_name)).date()
        except (SchedulingError, ZoneInfoNotFoundError, ValueError):
            usage_date = datetime.now(UTC).date()
        rows = await self.repository.budget_rows(workspace_id, usage_date)
        by_status = {
            status: AutomationBudgetUsage(requests=count, tokens=tokens)
            for status, count, tokens in rows
        }
        empty = AutomationBudgetUsage(requests=0, tokens=0)
        statuses = ("reserved", "submitted", "settled", "uncertain", "released")
        values = {status: by_status.get(status, empty) for status in statuses}
        accounted_statuses = ("reserved", "submitted", "settled", "uncertain")
        accounted = AutomationBudgetUsage(
            requests=sum(values[status].requests for status in accounted_statuses),
            tokens=sum(values[status].tokens for status in accounted_statuses),
        )
        return AutomationBudgetSummary(
            workspace_usage_date=usage_date,
            reserved=values["reserved"],
            submitted=values["submitted"],
            settled=values["settled"],
            uncertain=values["uncertain"],
            released=values["released"],
            accounted=accounted,
            remaining_workspace_requests=None,
            remaining_workspace_tokens=None,
            remaining_global_requests=None,
            remaining_global_tokens=None,
        )

    @staticmethod
    def _run_read(run, *, items=None) -> AutomationRunRead:
        from app.schemas.automation_operations import (
            AutomationDiscoveryEvidenceRead,
            AutomationRunItemRead,
        )
        return AutomationRunRead(
            id=run.id,
            workspace_id=run.workspace_id,
            policy_id=run.policy_id,
            policy_revision=run.policy_revision,
            local_date=run.local_date,
            scheduled_for=run.scheduled_for,
            status=run.status,
            started_at=run.started_at,
            completed_at=run.completed_at,
            selected_count=run.selected_count,
            generated_count=run.generated_count,
            queued_count=run.queued_count,
            skipped_count=run.skipped_count,
            failed_count=run.failed_count,
            error_category=run.error_category,
            items=[
                AutomationRunItemRead(
                    id=item.id,
                    product_id=item.product_id,
                    selection_rank=item.selection_rank,
                    status=item.status,
                    generation_state=item.generation_state,
                    generation_started_at=item.generation_started_at,
                    generation_completed_at=item.generation_completed_at,
                    queue_item_id=item.queue_item_id,
                    queue_created_at=item.queue_created_at,
                    failure_category=item.failure_category,
                    external_product_id=item.external_product_id,
                    selection_policy=item.selection_policy,
                    selection_metrics=item.selection_metrics,
                    selected_at=item.selected_at,
                    affiliate_url_fingerprint=item.affiliate_url_fingerprint,
                    affiliate_url_continuity_status=item.affiliate_url_continuity_status,
                )
                for item in (items or [])
            ],
            discovery_evidence=(
                AutomationDiscoveryEvidenceRead.model_validate(run.discovery_evidence)
                if run.discovery_evidence is not None
                else None
            ),
        )

    @staticmethod
    def _reservation_read(item) -> AutomationReservationRead:
        return AutomationReservationRead(
            id=item.id,
            workspace_id=item.workspace_id,
            run_id=item.run_id,
            run_item_id=item.run_item_id,
            product_id=getattr(item.run_item, "product_id", None),
            provider=item.provider,
            requested_model=item.requested_model,
            actual_model=item.actual_model,
            workspace_usage_date=item.workspace_usage_date,
            global_usage_date=item.global_usage_date,
            status=item.status,
            reserved_tokens=item.reserved_tokens,
            actual_input_tokens=item.actual_input_tokens,
            actual_output_tokens=item.actual_output_tokens,
            actual_total_tokens=item.actual_total_tokens,
            usage_complete=item.usage_complete,
            submitted_at=item.submitted_at,
            settled_at=item.settled_at,
            created_at=item.created_at,
            updated_at=item.updated_at,
            reviewed_by_id=getattr(item.review, "reviewed_by_id", None),
            reviewed_at=getattr(item.review, "reviewed_at", None),
            review_note=getattr(item.review, "review_note", None),
        )

    @staticmethod
    def _validate_date_range(created_from: datetime | None, created_to: datetime | None) -> None:
        if created_from and created_to and created_from > created_to:
            raise ValidationError("created_from must be before or equal to created_to")
