from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from sqlalchemy import String, and_, case, cast, distinct, exists, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.enums import (
    BotPermissionStatus,
    FacebookPageValidationStatus,
    ProductStatus,
    QueueStatus,
)
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.facebook_page import FacebookPage
from app.models.product import Product
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace_settings import WorkspaceSettings
from app.repositories.automation_operations import AutomationOperationsRepository
from app.services.automation_scheduling import SchedulingError, resolve_timezone


@dataclass(frozen=True)
class ActivityRecord:
    resource_type: str
    resource_id: UUID
    title: str
    status: str
    occurred_at: datetime


@dataclass(frozen=True)
class ProviderPublishingCounts:
    published: int
    failed: int


@dataclass(frozen=True)
class PublishingSummary:
    published_today: int
    failed_today: int
    ambiguous_unresolved: int
    by_provider: dict[str, ProviderPublishingCounts]


@dataclass(frozen=True)
class AttentionRecord:
    queue_id: UUID
    title: str
    provider: str
    issue: str
    error_code: str | None
    message: str | None
    occurred_at: datetime


@dataclass(frozen=True)
class TelegramDestinationReadiness:
    total: int
    active: int
    permission_granted: int


@dataclass(frozen=True)
class FacebookDestinationReadiness:
    total: int
    active: int
    validated: int
    publishing_permission_verified: bool


@dataclass(frozen=True)
class DestinationReadiness:
    telegram: TelegramDestinationReadiness
    facebook: FacebookDestinationReadiness


@dataclass(frozen=True)
class DashboardSnapshot:
    product_counts: dict[ProductStatus, int]
    queue_counts: dict[QueueStatus, int]
    channel_total: int
    active_channels: int
    recent_activity: list[ActivityRecord]
    publishing: PublishingSummary
    attention_items: list[AttentionRecord]
    destination_readiness: DestinationReadiness
    automation: "AutomationObservability"


@dataclass(frozen=True)
class AutomationRunRecord:
    id: UUID
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    selected_count: int
    generated_count: int
    queued_count: int
    published_count: int | None
    skipped_count: int
    failed_count: int
    error_category: str | None
    stale: bool
    duration_seconds: int | None
    discovered_count: int | None = None


@dataclass(frozen=True)
class AutomationBudgetRecord:
    status: str
    usage_date: object | None
    accounted_requests: int | None
    accounted_tokens: int | None
    remaining_requests: int | None
    remaining_tokens: int | None


@dataclass(frozen=True)
class OperationalAlertRecord:
    alert_type: str
    severity: str
    target_id: UUID | None
    provider: str | None
    status: str
    occurred_at: datetime
    age_seconds: int | None
    count: int | None
    message: str


@dataclass(frozen=True)
class AutomationObservability:
    run: AutomationRunRecord | None
    uncertain_reservation_count: int
    unresolved_telegram_attempt_count: int
    budget: AutomationBudgetRecord
    alerts: list[OperationalAlertRecord]


class DashboardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_workspace_timezone(self, workspace_id: UUID) -> str | None:
        result = await self.session.execute(
            select(WorkspaceSettings.timezone).where(
                WorkspaceSettings.workspace_id == workspace_id
            )
        )
        return result.scalar_one_or_none()

    async def get_snapshot(
        self,
        workspace_id: UUID,
        *,
        activity_limit: int = 10,
        day_start_utc: datetime,
        day_end_utc: datetime,
        generated_at: datetime,
    ) -> DashboardSnapshot:
        product_counts = await self._product_counts()
        queue_counts = await self._queue_counts(workspace_id)
        channel_total, active_channels = await self._channel_counts(workspace_id)
        recent_activity = await self._recent_activity(
            workspace_id,
            limit=activity_limit,
        )
        publishing = await self._publishing_summary(
            workspace_id,
            day_start_utc=day_start_utc,
            day_end_utc=day_end_utc,
        )
        attention_items = await self._attention_items(workspace_id)
        destination_readiness = await self._destination_readiness(workspace_id)
        automation = await self._automation_observability(
            workspace_id, generated_at, attention_items
        )
        return DashboardSnapshot(
            product_counts=product_counts,
            queue_counts=queue_counts,
            channel_total=channel_total,
            active_channels=active_channels,
            recent_activity=recent_activity,
            publishing=publishing,
            attention_items=attention_items,
            destination_readiness=destination_readiness,
            automation=automation,
        )

    async def _automation_observability(
        self,
        workspace_id: UUID,
        generated_at: datetime,
        attention_items: list[AttentionRecord],
    ) -> AutomationObservability:
        run = await self.session.scalar(
            select(AutomationRun)
            .where(AutomationRun.workspace_id == workspace_id)
            .order_by(AutomationRun.created_at.desc(), AutomationRun.id.desc())
            .limit(1)
        )
        run_record = None
        if run is not None:
            duration = None
            if run.started_at is not None:
                started_at = self._as_utc(run.started_at)
                end = self._as_utc(run.completed_at) if run.completed_at else generated_at
                duration = max(0, int((end - started_at).total_seconds()))
            stale = bool(
                run.status in {"claimed", "running"}
                and run.lease_expires_at is not None
                and run.lease_expires_at <= generated_at
            )
            published_count = await self.session.scalar(
                select(func.count(QueueItem.id))
                .join(
                    AutomationRunItem,
                    AutomationRunItem.queue_item_id == QueueItem.id,
                )
                .where(
                    AutomationRunItem.run_id == run.id,
                    QueueItem.workspace_id == workspace_id,
                    QueueItem.status == QueueStatus.PUBLISHED,
                )
            )
            run_record = AutomationRunRecord(
                id=run.id,
                status=run.status,
                created_at=run.created_at,
                started_at=run.started_at,
                completed_at=run.completed_at,
                selected_count=run.selected_count,
                generated_count=run.generated_count,
                queued_count=run.queued_count,
                published_count=int(published_count or 0),
                skipped_count=run.skipped_count,
                failed_count=run.failed_count,
                error_category=run.error_category,
                stale=stale,
                duration_seconds=duration,
            )

        uncertain_count = int(
            await self.session.scalar(
                select(func.count(AutomationAIUsageReservation.id)).where(
                    AutomationAIUsageReservation.workspace_id == workspace_id,
                    AutomationAIUsageReservation.status == "uncertain",
                )
            )
            or 0
        )
        unresolved_count, unresolved = await self._unresolved_telegram_attempts(
            workspace_id, generated_at
        )
        budget = await self._automation_budget(workspace_id, generated_at)

        alerts: list[OperationalAlertRecord] = []
        if run_record is not None and run_record.stale:
            alerts.append(
                OperationalAlertRecord(
                    alert_type="stale_run",
                    severity="critical",
                    target_id=run_record.id,
                    provider=None,
                    status=run_record.status,
                    occurred_at=self._as_utc(
                        run_record.started_at or run_record.created_at
                    ),
                    age_seconds=self._age_seconds(
                        run_record.started_at or run_record.created_at, generated_at
                    ),
                    count=None,
                    message="Automation run lease has expired and requires review.",
                )
            )
        if budget.status == "exhausted":
            alerts.append(
                OperationalAlertRecord(
                    alert_type="ai_budget_exhausted",
                    severity="warning",
                    target_id=None,
                    provider=None,
                    status="exhausted",
                    occurred_at=generated_at,
                    age_seconds=0,
                    count=None,
                    message=(
                        "AI request or token capacity is exhausted for the "
                        "current accounting day."
                    ),
                )
            )
        if uncertain_count:
            alerts.append(
                OperationalAlertRecord(
                    alert_type="ai_uncertain_reservations",
                    severity="critical",
                    target_id=None,
                    provider=None,
                    status="uncertain",
                    occurred_at=generated_at,
                    age_seconds=0,
                    count=uncertain_count,
                    message="AI provider outcome is uncertain; reserved usage remains retained.",
                )
            )
        alerts.extend(unresolved)
        alerts.extend(
            OperationalAlertRecord(
                alert_type="publishing_ambiguous",
                severity="critical",
                target_id=item.queue_id,
                provider=item.provider,
                status="ambiguous",
                occurred_at=item.occurred_at,
                age_seconds=self._age_seconds(item.occurred_at, generated_at),
                count=None,
                message="Publishing outcome is ambiguous and requires operator review.",
            )
            for item in attention_items
            if item.issue == "ambiguous"
        )
        alerts.sort(
            key=lambda item: (
                -item.occurred_at.timestamp(),
                str(item.target_id or ""),
                item.alert_type,
            )
        )
        return AutomationObservability(
            run=run_record,
            uncertain_reservation_count=uncertain_count,
            unresolved_telegram_attempt_count=unresolved_count,
            budget=budget,
            alerts=alerts[:25],
        )

    async def _unresolved_telegram_attempts(
        self, workspace_id: UUID, generated_at: datetime
    ) -> tuple[int, list[OperationalAlertRecord]]:
        later_attempt = aliased(QueuePublishAttempt)
        unresolved_filter = (
            QueuePublishAttempt.provider == "telegram",
            QueuePublishAttempt.status == "started",
            ~exists(
                select(later_attempt.id).where(
                    later_attempt.queue_id == QueuePublishAttempt.queue_id,
                    later_attempt.attempt_number > QueuePublishAttempt.attempt_number,
                    later_attempt.status.in_(
                        ["succeeded", "failed", "ambiguous"]
                    ),
                )
            ),
        )
        total = int(
            await self.session.scalar(
                select(func.count(QueuePublishAttempt.id))
                .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
                .where(
                    QueueItem.workspace_id == workspace_id,
                    *unresolved_filter,
                )
            )
            or 0
        )
        result = await self.session.execute(
            select(
                QueuePublishAttempt.queue_id,
                QueuePublishAttempt.occurred_at,
            )
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(
                QueueItem.workspace_id == workspace_id,
                *unresolved_filter,
            )
            .order_by(
                QueuePublishAttempt.occurred_at.desc(),
                QueuePublishAttempt.queue_id.asc(),
            )
            .limit(25)
        )
        return total, [
            OperationalAlertRecord(
                alert_type="telegram_unresolved_attempt",
                severity="critical",
                target_id=row.queue_id,
                provider="telegram",
                status="started",
                occurred_at=row.occurred_at,
                age_seconds=self._age_seconds(row.occurred_at, generated_at),
                count=None,
                message=(
                    "Telegram submission may have occurred; retry remains "
                    "blocked pending operator resolution."
                ),
            )
            for row in result
        ]

    async def _automation_budget(
        self, workspace_id: UUID, generated_at: datetime
    ) -> AutomationBudgetRecord:
        settings = get_settings()
        required = (
            settings.automation_ai_workspace_daily_request_limit,
            settings.automation_ai_global_daily_request_limit,
            settings.automation_ai_workspace_daily_token_limit,
            settings.automation_ai_global_daily_token_limit,
            settings.automation_ai_max_output_tokens,
        )
        operations = AutomationOperationsRepository(self.session)
        timezone_name = await operations.get_workspace_timezone(workspace_id)
        try:
            workspace_date = generated_at.astimezone(
                resolve_timezone(timezone_name)
            ).date()
        except (SchedulingError, ZoneInfoNotFoundError, ValueError):
            return AutomationBudgetRecord(
                status="unavailable",
                usage_date=None,
                accounted_requests=None,
                accounted_tokens=None,
                remaining_requests=None,
                remaining_tokens=None,
            )
        workspace_requests, workspace_tokens = await operations.budget_usage(
            AutomationAIUsageReservation.workspace_id == workspace_id,
            AutomationAIUsageReservation.workspace_usage_date == workspace_date,
        )
        global_date = generated_at.astimezone(UTC).date()
        global_requests, global_tokens = await operations.budget_usage(
            AutomationAIUsageReservation.global_usage_date == global_date,
        )
        if not settings.automation_ai_budget_enabled or any(
            value is None or value <= 0 for value in required
        ):
            return AutomationBudgetRecord(
                status="unavailable",
                usage_date=workspace_date,
                accounted_requests=workspace_requests,
                accounted_tokens=workspace_tokens,
                remaining_requests=None,
                remaining_tokens=None,
            )
        exhausted = (
            workspace_requests >= settings.automation_ai_workspace_daily_request_limit
            or workspace_tokens >= settings.automation_ai_workspace_daily_token_limit
            or global_requests >= settings.automation_ai_global_daily_request_limit
            or global_tokens >= settings.automation_ai_global_daily_token_limit
        )
        return AutomationBudgetRecord(
            status="exhausted" if exhausted else "configured",
            usage_date=workspace_date,
            accounted_requests=workspace_requests,
            accounted_tokens=workspace_tokens,
            remaining_requests=max(
                settings.automation_ai_workspace_daily_request_limit - workspace_requests,
                0,
            ),
            remaining_tokens=max(
                settings.automation_ai_workspace_daily_token_limit - workspace_tokens,
                0,
            ),
        )

    @staticmethod
    def _age_seconds(occurred_at: datetime, generated_at: datetime) -> int:
        return max(
            0,
            int(
                (generated_at - DashboardRepository._as_utc(occurred_at)).total_seconds()
            ),
        )

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    async def _publishing_summary(
        self,
        workspace_id: UUID,
        *,
        day_start_utc: datetime,
        day_end_utc: datetime,
    ) -> PublishingSummary:
        published_today_result = await self.session.execute(
            select(func.count(QueueItem.id)).where(
                QueueItem.workspace_id == workspace_id,
                QueueItem.status == QueueStatus.PUBLISHED,
                QueueItem.published_at >= day_start_utc,
                QueueItem.published_at < day_end_utc,
            )
        )
        published_today = int(published_today_result.scalar_one() or 0)

        published_result = await self.session.execute(
            select(QueueItem.provider, func.count(QueueItem.id))
            .where(
                QueueItem.workspace_id == workspace_id,
                QueueItem.status == QueueStatus.PUBLISHED,
            )
            .group_by(QueueItem.provider)
        )
        published_by_provider = {
            provider: int(count) for provider, count in published_result.all()
        }

        failed_result = await self.session.execute(
            select(
                QueueItem.provider,
                func.count(QueueItem.id),
            )
            .where(
                QueueItem.workspace_id == workspace_id,
                QueueItem.status == QueueStatus.FAILED,
            )
            .group_by(QueueItem.provider)
        )
        failed_by_provider = {
            provider: int(count) for provider, count in failed_result.all()
        }
        failed_total_result = await self.session.execute(
            select(func.count(distinct(QueuePublishAttempt.queue_id)))
            .select_from(QueuePublishAttempt)
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(
                QueueItem.workspace_id == workspace_id,
                QueuePublishAttempt.status == "failed",
                QueuePublishAttempt.occurred_at >= day_start_utc,
                QueuePublishAttempt.occurred_at < day_end_utc,
            )
        )
        failed_today = int(failed_total_result.scalar_one() or 0)

        latest_attempt_numbers = (
            select(
                QueuePublishAttempt.queue_id,
                func.max(QueuePublishAttempt.attempt_number).label("latest_attempt_number"),
            )
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(QueueItem.workspace_id == workspace_id)
            .group_by(QueuePublishAttempt.queue_id)
            .subquery()
        )
        ambiguous_result = await self.session.execute(
            select(func.count(QueueItem.id))
            .select_from(QueueItem)
            .join(
                latest_attempt_numbers,
                latest_attempt_numbers.c.queue_id == QueueItem.id,
            )
            .join(
                QueuePublishAttempt,
                and_(
                    QueuePublishAttempt.queue_id == QueueItem.id,
                    QueuePublishAttempt.attempt_number
                    == latest_attempt_numbers.c.latest_attempt_number,
                ),
            )
            .where(
                QueueItem.workspace_id == workspace_id,
                QueueItem.status != QueueStatus.PUBLISHED,
                QueuePublishAttempt.status == "ambiguous",
            )
        )
        ambiguous_unresolved = int(ambiguous_result.scalar_one() or 0)

        provider_counts = {
            provider: ProviderPublishingCounts(
                published=published_by_provider.get(provider, 0),
                failed=failed_by_provider.get(provider, 0),
            )
            for provider in ("telegram", "facebook")
        }
        return PublishingSummary(
            published_today=published_today,
            failed_today=failed_today,
            ambiguous_unresolved=ambiguous_unresolved,
            by_provider=provider_counts,
        )

    async def _attention_items(self, workspace_id: UUID) -> list[AttentionRecord]:
        latest_attempt_numbers = (
            select(
                QueuePublishAttempt.queue_id,
                func.max(QueuePublishAttempt.attempt_number).label("latest_attempt_number"),
            )
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(QueueItem.workspace_id == workspace_id)
            .group_by(QueuePublishAttempt.queue_id)
            .subquery()
        )
        latest_attempt = (
            select(
                QueuePublishAttempt.queue_id.label("queue_id"),
                QueuePublishAttempt.status.label("status"),
                QueuePublishAttempt.error_code.label("error_code"),
                QueuePublishAttempt.occurred_at.label("occurred_at"),
            )
            .join(
                latest_attempt_numbers,
                and_(
                    QueuePublishAttempt.queue_id == latest_attempt_numbers.c.queue_id,
                    QueuePublishAttempt.attempt_number
                    == latest_attempt_numbers.c.latest_attempt_number,
                ),
            )
            .subquery()
        )
        issue = case(
            (latest_attempt.c.status == "ambiguous", literal("ambiguous")),
            else_=literal("failed"),
        ).label("issue")
        occurred_at = case(
            (
                latest_attempt.c.status.in_(["failed", "ambiguous"]),
                latest_attempt.c.occurred_at,
            ),
            else_=QueueItem.updated_at,
        ).label("occurred_at")
        result = await self.session.execute(
            select(
                QueueItem.id,
                func.coalesce(QueueItem.title, literal("Queue item")).label("title"),
                QueueItem.provider,
                issue,
                latest_attempt.c.error_code,
                occurred_at,
            )
            .outerjoin(latest_attempt, latest_attempt.c.queue_id == QueueItem.id)
            .where(
                QueueItem.workspace_id == workspace_id,
                (
                    (QueueItem.status == QueueStatus.FAILED)
                    | (
                        (QueueItem.status != QueueStatus.PUBLISHED)
                        & (latest_attempt.c.status == "ambiguous")
                    )
                ),
            )
            .order_by(occurred_at.desc(), QueueItem.id.asc())
            .limit(10)
        )
        return [
            AttentionRecord(
                queue_id=row.id,
                title=row.title,
                provider=row.provider,
                issue=row.issue,
                error_code=row.error_code,
                message=None,
                occurred_at=row.occurred_at,
            )
            for row in result
        ]

    async def _destination_readiness(self, workspace_id: UUID) -> DestinationReadiness:
        telegram_result = await self.session.execute(
            select(
                func.count(TelegramChannel.id),
                func.coalesce(
                    func.sum(case((TelegramChannel.is_active.is_(True), 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                TelegramChannel.is_active.is_(True)
                                & TelegramChannel.can_post_messages.is_(True)
                                & TelegramChannel.bot_permission_status.in_(
                                    [
                                        BotPermissionStatus.GRANTED,
                                        BotPermissionStatus.PARTIAL,
                                    ]
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(TelegramChannel.workspace_id == workspace_id)
        )
        telegram_total, telegram_active, telegram_permission_granted = telegram_result.one()

        facebook_result = await self.session.execute(
            select(
                func.count(FacebookPage.id),
                func.coalesce(
                    func.sum(case((FacebookPage.is_active.is_(True), 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FacebookPage.is_active.is_(True)
                                & (
                                    FacebookPage.validation_status
                                    == FacebookPageValidationStatus.VALID
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(FacebookPage.workspace_id == workspace_id)
        )
        facebook_total, facebook_active, facebook_validated = facebook_result.one()
        return DestinationReadiness(
            telegram=TelegramDestinationReadiness(
                total=int(telegram_total),
                active=int(telegram_active),
                permission_granted=int(telegram_permission_granted),
            ),
            facebook=FacebookDestinationReadiness(
                total=int(facebook_total),
                active=int(facebook_active),
                validated=int(facebook_validated),
                publishing_permission_verified=False,
            ),
        )

    async def _product_counts(self) -> dict[ProductStatus, int]:
        result = await self.session.execute(
            select(Product.status, func.count(Product.id)).group_by(Product.status)
        )
        return {status: count for status, count in result.all()}

    async def _queue_counts(self, workspace_id: UUID) -> dict[QueueStatus, int]:
        result = await self.session.execute(
            select(QueueItem.status, func.count(QueueItem.id))
            .where(QueueItem.workspace_id == workspace_id)
            .group_by(QueueItem.status)
        )
        return {status: count for status, count in result.all()}

    async def _channel_counts(self, workspace_id: UUID) -> tuple[int, int]:
        result = await self.session.execute(
            select(
                func.count(TelegramChannel.id),
                func.coalesce(
                    func.sum(case((TelegramChannel.is_active.is_(True), 1), else_=0)),
                    0,
                ),
            ).where(TelegramChannel.workspace_id == workspace_id)
        )
        total, active = result.one()
        return int(total), int(active)

    async def _recent_activity(
        self,
        workspace_id: UUID,
        *,
        limit: int,
    ) -> list[ActivityRecord]:
        products = select(
            literal("product").label("resource_type"),
            Product.id.label("resource_id"),
            Product.title.label("title"),
            cast(Product.status, String).label("status"),
            Product.created_at.label("occurred_at"),
        )
        queue_items = select(
            literal("queue").label("resource_type"),
            QueueItem.id.label("resource_id"),
            func.coalesce(QueueItem.title, literal("Queue item")).label("title"),
            cast(QueueItem.status, String).label("status"),
            QueueItem.created_at.label("occurred_at"),
        ).where(QueueItem.workspace_id == workspace_id)
        activity = union_all(products, queue_items).subquery()
        result = await self.session.execute(
            select(activity).order_by(activity.c.occurred_at.desc()).limit(limit)
        )
        return [
            ActivityRecord(
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                title=row.title,
                status=row.status.lower(),
                occurred_at=row.occurred_at,
            )
            for row in result
        ]
