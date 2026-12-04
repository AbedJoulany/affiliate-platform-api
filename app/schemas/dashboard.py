from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.core.enums import ProductStatus, QueueStatus
from app.schemas.health import DashboardHealth


class ProductTotals(BaseModel):
    total: int
    by_status: dict[ProductStatus, int]


class QueueCounts(BaseModel):
    total: int
    by_status: dict[QueueStatus, int]


class ChannelCounts(BaseModel):
    total: int
    active: int
    inactive: int


class RecentActivity(BaseModel):
    resource_type: Literal["product", "queue"]
    resource_id: UUID
    title: str
    status: str
    occurred_at: datetime


class DashboardSystemStatus(BaseModel):
    status: Literal["operational"]
    database: Literal["up"]
    generated_at: datetime


class DashboardReporting(BaseModel):
    timezone: str
    day_start_utc: datetime
    day_end_utc: datetime
    generated_at: datetime


class PublishingProviderCounts(BaseModel):
    published: int
    failed: int


class PublishingByProvider(BaseModel):
    telegram: PublishingProviderCounts
    facebook: PublishingProviderCounts


class DashboardPublishing(BaseModel):
    published_today: int
    failed_today: int
    ambiguous_unresolved: int
    by_provider: PublishingByProvider


class DashboardAttentionItem(BaseModel):
    queue_id: UUID
    title: str
    provider: Literal["telegram", "facebook"]
    issue: Literal["failed", "ambiguous"]
    error_code: str | None
    message: str | None
    occurred_at: datetime


class TelegramDestinationReadiness(BaseModel):
    total: int
    active: int
    permission_granted: int


class FacebookDestinationReadiness(BaseModel):
    total: int
    active: int
    validated: int
    publishing_permission_verified: bool


class DashboardDestinationReadiness(BaseModel):
    telegram: TelegramDestinationReadiness
    facebook: FacebookDestinationReadiness


class DashboardBudgetSummary(BaseModel):
    status: Literal["configured", "exhausted", "unavailable"]
    workspace_usage_date: date | None
    accounted_requests: int | None
    accounted_tokens: int | None
    remaining_workspace_requests: int | None
    remaining_workspace_tokens: int | None


class DashboardOperationalAlert(BaseModel):
    alert_type: Literal[
        "stale_run",
        "ai_budget_exhausted",
        "ai_uncertain_reservations",
        "telegram_unresolved_attempt",
        "publishing_ambiguous",
    ]
    severity: Literal["warning", "critical"]
    target_id: UUID | None
    provider: Literal["telegram", "facebook"] | None
    status: str
    occurred_at: datetime
    age_seconds: int | None
    count: int | None = None
    message: str


class DashboardAutomationSummary(BaseModel):
    latest_run_id: UUID | None
    latest_run_status: str | None
    latest_run_created_at: datetime | None
    latest_run_started_at: datetime | None
    latest_run_completed_at: datetime | None
    latest_run_duration_seconds: int | None
    latest_run_stale: bool
    discovered_count: int | None
    selected_count: int | None
    generated_count: int | None
    queued_count: int | None
    published_count: int | None
    skipped_count: int | None
    failed_count: int | None
    failure_category: str | None
    uncertain_reservation_count: int
    unresolved_telegram_attempt_count: int
    budget: DashboardBudgetSummary
    alerts: list[DashboardOperationalAlert]


class DashboardAutomation(BaseModel):
    status: Literal["not_configured"]
    last_run_at: datetime | None
    observability: DashboardAutomationSummary | None = None


class DashboardResponse(BaseModel):
    products: ProductTotals
    queue: QueueCounts
    channels: ChannelCounts
    recent_activity: list[RecentActivity]
    system_status: DashboardSystemStatus
    reporting: DashboardReporting
    publishing: DashboardPublishing
    attention_items: list[DashboardAttentionItem]
    destination_readiness: DashboardDestinationReadiness
    automation: DashboardAutomation
    health: DashboardHealth | None = None
