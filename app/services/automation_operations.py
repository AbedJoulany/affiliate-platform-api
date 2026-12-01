from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from app.auth.models import User
from app.core.enums import UserRole, WorkspaceMembershipRole
from app.repositories.automation_operations import AutomationOperationsRepository
from app.repositories.workspace import WorkspaceMembershipRepository
from app.schemas.automation_operations import (
    AutomationBudgetSummary,
    AutomationBudgetUsage,
    AutomationReservationListResponse,
    AutomationReservationQuery,
    AutomationReservationRead,
    AutomationRunDetailResponse,
    AutomationRunListResponse,
    AutomationRunQuery,
    AutomationRunRead,
)
from app.services.automation_scheduling import SchedulingError, resolve_timezone
from app.services.exceptions import ForbiddenError, NotFoundError, ValidationError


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
        from app.schemas.automation_operations import AutomationRunItemRead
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
                )
                for item in (items or [])
            ],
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
        )

    @staticmethod
    def _validate_date_range(created_from: datetime | None, created_to: datetime | None) -> None:
        if created_from and created_to and created_from > created_to:
            raise ValidationError("created_from must be before or equal to created_to")
