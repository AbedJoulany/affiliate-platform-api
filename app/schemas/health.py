from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class DependencyStatus(BaseModel):
    status: Literal["up", "down"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[Literal["database", "redis"], DependencyStatus]


class WorkerHealthResponse(BaseModel):
    """Aggregate Celery Beat/worker pipeline liveness (Phase B Task 2)."""

    status: Literal["healthy", "degraded", "unknown"]
    last_heartbeat_at: datetime | None = None
    age_seconds: int | None = None


class DashboardHealthIndicator(BaseModel):
    status: Literal["healthy", "unhealthy", "stale", "unavailable"]
    last_observed_at: datetime | None = None
    age_seconds: int | None = None


class DashboardEventHealth(BaseModel):
    scope: Literal["process"]
    consumer: DashboardHealthIndicator
    last_activity: DashboardHealthIndicator
    metrics_fresh_at: datetime | None = None
    reconnect_count: int | None = None
    invalid_json_count: int | None = None
    invalid_schema_count: int | None = None
    broadcaster_delivery_failure_count: int | None = None
    last_broadcaster_failure_at: datetime | None = None


class DashboardHealth(BaseModel):
    worker: DashboardHealthIndicator
    scheduler: DashboardHealthIndicator
    events: DashboardEventHealth
