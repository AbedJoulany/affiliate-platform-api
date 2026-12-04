from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ProductStatus, QueueStatus
from app.events.deps import get_event_health_metrics
from app.repositories.dashboard import DashboardRepository
from app.schemas.dashboard import (
    ChannelCounts,
    DashboardAttentionItem,
    DashboardAutomation,
    DashboardAutomationSummary,
    DashboardBudgetSummary,
    DashboardDestinationReadiness,
    DashboardOperationalAlert,
    DashboardPublishing,
    DashboardReporting,
    DashboardResponse,
    DashboardSystemStatus,
    FacebookDestinationReadiness,
    ProductTotals,
    PublishingByProvider,
    PublishingProviderCounts,
    QueueCounts,
    RecentActivity,
    TelegramDestinationReadiness,
)
from app.schemas.health import (
    DashboardEventHealth,
    DashboardHealth,
    DashboardHealthIndicator,
)
from app.services.worker_health import WorkerHealthService


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self.dashboard_repo = DashboardRepository(session)

    async def get_dashboard(
        self,
        workspace_id: UUID,
        *,
        activity_limit: int = 10,
        now: datetime | None = None,
        include_health: bool = False,
    ) -> DashboardResponse:
        generated_at = self._as_utc(now or datetime.now(UTC))
        timezone_name = await self.dashboard_repo.get_workspace_timezone(workspace_id)
        reporting = self._reporting_window(timezone_name, generated_at)
        snapshot = await self.dashboard_repo.get_snapshot(
            workspace_id,
            activity_limit=activity_limit,
            day_start_utc=reporting.day_start_utc,
            day_end_utc=reporting.day_end_utc,
            generated_at=reporting.generated_at,
        )
        product_counts = {
            status: snapshot.product_counts.get(status, 0) for status in ProductStatus
        }
        queue_counts = {
            status: snapshot.queue_counts.get(status, 0) for status in QueueStatus
        }
        health = await self._health_snapshot() if include_health else None
        return DashboardResponse(
            products=ProductTotals(
                total=sum(product_counts.values()),
                by_status=product_counts,
            ),
            queue=QueueCounts(
                total=sum(queue_counts.values()),
                by_status=queue_counts,
            ),
            channels=ChannelCounts(
                total=snapshot.channel_total,
                active=snapshot.active_channels,
                inactive=snapshot.channel_total - snapshot.active_channels,
            ),
            recent_activity=[
                RecentActivity(
                    resource_type=item.resource_type,
                    resource_id=item.resource_id,
                    title=item.title,
                    status=item.status,
                    occurred_at=item.occurred_at,
                )
                for item in snapshot.recent_activity
            ],
            system_status=DashboardSystemStatus(
                status="operational",
                database="up",
                generated_at=reporting.generated_at,
            ),
            reporting=DashboardReporting(
                timezone=reporting.timezone,
                day_start_utc=reporting.day_start_utc,
                day_end_utc=reporting.day_end_utc,
                generated_at=reporting.generated_at,
            ),
            publishing=DashboardPublishing(
                published_today=snapshot.publishing.published_today,
                failed_today=snapshot.publishing.failed_today,
                ambiguous_unresolved=snapshot.publishing.ambiguous_unresolved,
                by_provider=PublishingByProvider(
                    telegram=PublishingProviderCounts(
                        published=snapshot.publishing.by_provider["telegram"].published,
                        failed=snapshot.publishing.by_provider["telegram"].failed,
                    ),
                    facebook=PublishingProviderCounts(
                        published=snapshot.publishing.by_provider["facebook"].published,
                        failed=snapshot.publishing.by_provider["facebook"].failed,
                    ),
                ),
            ),
            attention_items=[
                DashboardAttentionItem(
                    queue_id=item.queue_id,
                    title=item.title,
                    provider=item.provider,
                    issue=item.issue,
                    error_code=item.error_code,
                    message=item.message,
                    occurred_at=item.occurred_at,
                )
                for item in snapshot.attention_items
            ],
            destination_readiness=DashboardDestinationReadiness(
                telegram=TelegramDestinationReadiness(
                    total=snapshot.destination_readiness.telegram.total,
                    active=snapshot.destination_readiness.telegram.active,
                    permission_granted=(
                        snapshot.destination_readiness.telegram.permission_granted
                    ),
                ),
                facebook=FacebookDestinationReadiness(
                    total=snapshot.destination_readiness.facebook.total,
                    active=snapshot.destination_readiness.facebook.active,
                    validated=snapshot.destination_readiness.facebook.validated,
                    publishing_permission_verified=(
                        snapshot.destination_readiness.facebook.publishing_permission_verified
                    ),
                ),
            ),
            automation=DashboardAutomation(
                status="not_configured",
                last_run_at=None,
                observability=DashboardAutomationSummary(
                    latest_run_id=snapshot.automation.run.id
                    if snapshot.automation.run
                    else None,
                    latest_run_status=snapshot.automation.run.status
                    if snapshot.automation.run
                    else None,
                    latest_run_created_at=snapshot.automation.run.created_at
                    if snapshot.automation.run
                    else None,
                    latest_run_started_at=snapshot.automation.run.started_at
                    if snapshot.automation.run
                    else None,
                    latest_run_completed_at=snapshot.automation.run.completed_at
                    if snapshot.automation.run
                    else None,
                    latest_run_duration_seconds=snapshot.automation.run.duration_seconds
                    if snapshot.automation.run
                    else None,
                    latest_run_stale=snapshot.automation.run.stale
                    if snapshot.automation.run
                    else False,
                    discovered_count=snapshot.automation.run.discovered_count
                    if snapshot.automation.run
                    else None,
                    selected_count=snapshot.automation.run.selected_count
                    if snapshot.automation.run
                    else None,
                    generated_count=snapshot.automation.run.generated_count
                    if snapshot.automation.run
                    else None,
                    queued_count=snapshot.automation.run.queued_count
                    if snapshot.automation.run
                    else None,
                    published_count=snapshot.automation.run.published_count
                    if snapshot.automation.run
                    else None,
                    skipped_count=snapshot.automation.run.skipped_count
                    if snapshot.automation.run
                    else None,
                    failed_count=snapshot.automation.run.failed_count
                    if snapshot.automation.run
                    else None,
                    failure_category=snapshot.automation.run.error_category
                    if snapshot.automation.run
                    else None,
                    uncertain_reservation_count=snapshot.automation.uncertain_reservation_count,
                    unresolved_telegram_attempt_count=(
                        snapshot.automation.unresolved_telegram_attempt_count
                    ),
                    budget=DashboardBudgetSummary(
                        status=snapshot.automation.budget.status,
                        workspace_usage_date=snapshot.automation.budget.usage_date,
                        accounted_requests=snapshot.automation.budget.accounted_requests,
                        accounted_tokens=snapshot.automation.budget.accounted_tokens,
                        remaining_workspace_requests=(
                            snapshot.automation.budget.remaining_requests
                        ),
                        remaining_workspace_tokens=(
                            snapshot.automation.budget.remaining_tokens
                        ),
                    ),
                    alerts=[
                        DashboardOperationalAlert(
                            alert_type=alert.alert_type,
                            severity=alert.severity,
                            target_id=alert.target_id,
                            provider=alert.provider,
                            status=alert.status,
                            occurred_at=alert.occurred_at,
                            age_seconds=alert.age_seconds,
                            count=alert.count,
                            message=alert.message,
                        )
                        for alert in snapshot.automation.alerts
                    ],
                ),
            ),
            health=health,
        )

    async def _health_snapshot(self) -> DashboardHealth:
        worker = await WorkerHealthService().check()
        worker_status = {
            "healthy": "healthy",
            "degraded": "stale",
            "unknown": "unavailable",
        }[worker.status]
        worker_indicator = DashboardHealthIndicator(
            status=worker_status,
            last_observed_at=worker.last_heartbeat_at,
            age_seconds=worker.age_seconds,
        )
        metrics = get_event_health_metrics().snapshot()
        event_status = DashboardHealthIndicator(
            status=(
                "healthy" if metrics.consumer_status == "healthy" else "unavailable"
            ),
            last_observed_at=metrics.consumer_observed_at,
        )
        activity_status = (
            "healthy" if metrics.last_activity_at is not None else "unavailable"
        )
        activity_age = None
        if metrics.last_activity_at is not None:
            activity_age = max(
                0,
                int((datetime.now(UTC) - metrics.last_activity_at).total_seconds()),
            )
        event_health = DashboardEventHealth(
            scope=metrics.scope,
            consumer=event_status,
            last_activity=DashboardHealthIndicator(
                status=activity_status,
                last_observed_at=metrics.last_activity_at,
                age_seconds=activity_age,
            ),
            metrics_fresh_at=metrics.metrics_fresh_at,
            reconnect_count=metrics.reconnect_count,
            invalid_json_count=metrics.invalid_json_count,
            invalid_schema_count=metrics.invalid_schema_count,
            broadcaster_delivery_failure_count=metrics.broadcaster_delivery_failure_count,
            last_broadcaster_failure_at=metrics.last_broadcaster_failure_at,
        )
        return DashboardHealth(
            worker=worker_indicator,
            scheduler=DashboardHealthIndicator(status="unavailable"),
            events=event_health,
        )

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @staticmethod
    def _reporting_window(
        timezone_name: str | None,
        generated_at: datetime,
    ) -> "ReportingWindow":
        try:
            timezone = ZoneInfo(timezone_name or "UTC")
            resolved_name = timezone_name or "UTC"
        except (TypeError, ValueError, ZoneInfoNotFoundError):
            timezone = ZoneInfo("UTC")
            resolved_name = "UTC"

        local_date = generated_at.astimezone(timezone).date()
        local_start = datetime.combine(local_date, time.min, tzinfo=timezone)
        local_end = datetime.combine(
            local_date + timedelta(days=1),
            time.min,
            tzinfo=timezone,
        )
        return ReportingWindow(
            timezone=resolved_name,
            day_start_utc=local_start.astimezone(UTC),
            day_end_utc=local_end.astimezone(UTC),
            generated_at=generated_at,
        )


@dataclass(frozen=True)
class ReportingWindow:
    timezone: str
    day_start_utc: datetime
    day_end_utc: datetime
    generated_at: datetime
