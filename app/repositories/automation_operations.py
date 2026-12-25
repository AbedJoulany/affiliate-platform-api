from datetime import date
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_operations import AutomationOperatorAuditEvent
from app.models.automation_pilot import AutomationPilot
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.workspace_settings import WorkspaceSettings


class AutomationOperationsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_runs(self, workspace_id: UUID, query) -> tuple[list[AutomationRun], int]:
        filters = [AutomationRun.workspace_id == workspace_id]
        if query.status:
            filters.append(AutomationRun.status == query.status)
        if query.created_from:
            filters.append(AutomationRun.created_at >= query.created_from)
        if query.created_to:
            filters.append(AutomationRun.created_at <= query.created_to)
        if query.local_date:
            filters.append(AutomationRun.local_date == query.local_date)
        total = int(
            (await self.session.scalar(select(func.count(AutomationRun.id)).where(*filters))) or 0
        )
        result = await self.session.execute(
            select(AutomationRun)
            .options(selectinload(AutomationRun.discovery_evidence))
            .where(*filters)
            .order_by(AutomationRun.created_at.desc(), AutomationRun.id.desc())
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(result.scalars().all()), total

    async def get_latest_pilot(self, workspace_id: UUID) -> AutomationPilot | None:
        result = await self.session.execute(
            select(AutomationPilot)
            .options(selectinload(AutomationPilot.slots))
            .where(AutomationPilot.workspace_id == workspace_id)
            .order_by(AutomationPilot.created_at.desc(), AutomationPilot.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_run(self, workspace_id: UUID, run_id: UUID) -> AutomationRun | None:
        return await self.session.scalar(
            select(AutomationRun).options(selectinload(AutomationRun.discovery_evidence)).where(
                AutomationRun.id == run_id,
                AutomationRun.workspace_id == workspace_id,
            )
        )

    async def list_run_items(
        self, workspace_id: UUID, run_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[AutomationRunItem], int]:
        filters = [AutomationRunItem.run_id == run_id, AutomationRun.workspace_id == workspace_id]
        total = int(
            (await self.session.scalar(
                select(func.count(AutomationRunItem.id))
                .join(AutomationRun, AutomationRun.id == AutomationRunItem.run_id)
                .where(*filters)
            ))
            or 0
        )
        result = await self.session.execute(
            select(AutomationRunItem)
            .join(AutomationRun, AutomationRun.id == AutomationRunItem.run_id)
            .where(*filters)
            .order_by(AutomationRunItem.selection_rank, AutomationRunItem.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), total

    async def list_reservations(
        self, workspace_id: UUID, query
    ) -> tuple[list[AutomationAIUsageReservation], int]:
        filters = [
            AutomationAIUsageReservation.workspace_id == workspace_id,
            AutomationRun.workspace_id == workspace_id,
            AutomationRunItem.run_id == AutomationAIUsageReservation.run_id,
            AutomationRunItem.id == AutomationAIUsageReservation.run_item_id,
        ]
        if query.status:
            filters.append(AutomationAIUsageReservation.status == query.status)
        if query.provider:
            filters.append(AutomationAIUsageReservation.provider == query.provider)
        if query.model:
            filters.append(AutomationAIUsageReservation.requested_model == query.model)
        if query.run_id:
            filters.append(AutomationAIUsageReservation.run_id == query.run_id)
        if query.created_from:
            filters.append(AutomationAIUsageReservation.created_at >= query.created_from)
        if query.created_to:
            filters.append(AutomationAIUsageReservation.created_at <= query.created_to)
        total = int(
            (
                await self.session.scalar(
                    select(func.count(AutomationAIUsageReservation.id))
                    .join(AutomationRun, AutomationRun.id == AutomationAIUsageReservation.run_id)
                    .join(
                        AutomationRunItem,
                        AutomationRunItem.id == AutomationAIUsageReservation.run_item_id,
                    )
                    .where(*filters)
                )
            )
            or 0
        )
        result = await self.session.execute(
            select(AutomationAIUsageReservation)
            .options(
                selectinload(AutomationAIUsageReservation.run_item),
                selectinload(AutomationAIUsageReservation.review),
            )
            .join(AutomationRun, AutomationRun.id == AutomationAIUsageReservation.run_id)
            .join(
                AutomationRunItem,
                AutomationRunItem.id == AutomationAIUsageReservation.run_item_id,
            )
            .where(*filters)
            .order_by(
                AutomationAIUsageReservation.created_at.desc(),
                AutomationAIUsageReservation.id.desc(),
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(result.scalars().all()), total

    async def get_reservation(
        self, workspace_id: UUID, reservation_id: UUID
    ) -> AutomationAIUsageReservation | None:
        return await self.session.scalar(
            select(AutomationAIUsageReservation).options(
                selectinload(AutomationAIUsageReservation.run_item),
                selectinload(AutomationAIUsageReservation.review),
            ).join(AutomationRun, AutomationRun.id == AutomationAIUsageReservation.run_id)
            .join(
                AutomationRunItem,
                AutomationRunItem.id == AutomationAIUsageReservation.run_item_id,
            )
            .where(
                AutomationAIUsageReservation.id == reservation_id,
                AutomationAIUsageReservation.workspace_id == workspace_id,
                AutomationRun.workspace_id == workspace_id,
                AutomationRunItem.run_id == AutomationAIUsageReservation.run_id,
            )
        )

    async def lock_reservation_for_action(
        self, workspace_id: UUID, reservation_id: UUID
    ) -> AutomationAIUsageReservation | None:
        result = await self.session.execute(
            select(AutomationAIUsageReservation)
            .options(
                selectinload(AutomationAIUsageReservation.run_item),
                selectinload(AutomationAIUsageReservation.review),
            )
            .join(AutomationRun, AutomationRun.id == AutomationAIUsageReservation.run_id)
            .join(
                AutomationRunItem,
                AutomationRunItem.id == AutomationAIUsageReservation.run_item_id,
            )
            .where(
                AutomationAIUsageReservation.id == reservation_id,
                AutomationAIUsageReservation.workspace_id == workspace_id,
                AutomationRun.workspace_id == workspace_id,
                AutomationRunItem.run_id == AutomationAIUsageReservation.run_id,
            )
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_successful_action(
        self, workspace_id: UUID, reservation_id: UUID, action: str
    ) -> AutomationOperatorAuditEvent | None:
        return await self.session.scalar(
            select(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.workspace_id == workspace_id,
                AutomationOperatorAuditEvent.target_reservation_id == reservation_id,
                AutomationOperatorAuditEvent.action == action,
                AutomationOperatorAuditEvent.outcome == "succeeded",
            )
        )

    async def get_by_idempotency_key(
        self, workspace_id: UUID, idempotency_key: str
    ) -> AutomationOperatorAuditEvent | None:
        return await self.session.scalar(
            select(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.workspace_id == workspace_id,
                AutomationOperatorAuditEvent.idempotency_key == idempotency_key,
            )
        )

    async def list_audit_events(self, workspace_id: UUID, query):
        filters = [AutomationOperatorAuditEvent.workspace_id == workspace_id]
        if query.action:
            filters.append(AutomationOperatorAuditEvent.action == query.action)
        if query.outcome:
            filters.append(AutomationOperatorAuditEvent.outcome == query.outcome)
        if query.target_reservation_id:
            filters.append(
                AutomationOperatorAuditEvent.target_reservation_id == query.target_reservation_id
            )
        if query.created_from:
            filters.append(AutomationOperatorAuditEvent.occurred_at >= query.created_from)
        if query.created_to:
            filters.append(AutomationOperatorAuditEvent.occurred_at <= query.created_to)
        total = int(
            (
                await self.session.scalar(
                    select(func.count(AutomationOperatorAuditEvent.id)).where(*filters)
                )
            )
            or 0
        )
        result = await self.session.execute(
            select(AutomationOperatorAuditEvent)
            .where(*filters)
            .order_by(
                AutomationOperatorAuditEvent.occurred_at.desc(),
                AutomationOperatorAuditEvent.id.desc(),
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(result.scalars().all()), total

    async def get_workspace_timezone(self, workspace_id: UUID) -> str:
        return (
            await self.session.scalar(
                select(WorkspaceSettings.timezone).where(
                    WorkspaceSettings.workspace_id == workspace_id
                )
            )
            or "UTC"
        )

    async def budget_rows(
        self, workspace_id: UUID, usage_date: date
    ) -> list[tuple[str, int, int]]:
        charged_tokens = self._charged_tokens()
        result = await self.session.execute(
            select(
                AutomationAIUsageReservation.status,
                func.count(AutomationAIUsageReservation.id),
                func.coalesce(func.sum(charged_tokens), 0),
            )
            .where(
                AutomationAIUsageReservation.workspace_id == workspace_id,
                AutomationAIUsageReservation.workspace_usage_date == usage_date,
            )
            .group_by(AutomationAIUsageReservation.status)
        )
        return [
            (str(status), int(requests), int(tokens))
            for status, requests, tokens in result.all()
        ]

    @staticmethod
    def _charged_tokens():
        return case(
            (
                AutomationAIUsageReservation.status == "settled",
                func.coalesce(AutomationAIUsageReservation.actual_total_tokens, 0),
            ),
            (
                AutomationAIUsageReservation.actual_total_tokens
                > AutomationAIUsageReservation.reserved_tokens,
                AutomationAIUsageReservation.actual_total_tokens,
            ),
            else_=AutomationAIUsageReservation.reserved_tokens,
        )

    async def budget_usage(self, *criteria) -> tuple[int, int]:
        """Return usage using the same charge expression as budget admission."""
        result = await self.session.execute(
            select(
                func.count(AutomationAIUsageReservation.id),
                func.coalesce(func.sum(self._charged_tokens()), 0),
            ).where(
                *criteria,
                AutomationAIUsageReservation.status != "released",
            )
        )
        requests, tokens = result.one()
        return int(requests), int(tokens)
