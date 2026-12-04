"""Process-local event transport health observations.

These counters describe one application process only. They are intentionally
best-effort and never participate in event delivery decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class EventHealthSnapshot:
    scope: str
    consumer_status: str
    consumer_observed_at: datetime | None
    last_activity_at: datetime | None
    metrics_fresh_at: datetime | None
    reconnect_count: int
    invalid_json_count: int
    invalid_schema_count: int
    broadcaster_delivery_failure_count: int
    last_broadcaster_failure_at: datetime | None


class EventHealthMetrics:
    """Small in-memory event health recorder for a single process."""

    def __init__(self) -> None:
        self._consumer_status = "unavailable"
        self._consumer_observed_at: datetime | None = None
        self._last_activity_at: datetime | None = None
        self._metrics_fresh_at: datetime | None = None
        self._reconnect_count = 0
        self._invalid_json_count = 0
        self._invalid_schema_count = 0
        self._broadcaster_delivery_failure_count = 0
        self._last_broadcaster_failure_at: datetime | None = None

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    def consumer_connected(self) -> None:
        self._consumer_status = "healthy"
        self._consumer_observed_at = self._now()
        self._metrics_fresh_at = self._consumer_observed_at

    def consumer_disconnected(self) -> None:
        self._consumer_status = "unavailable"
        self._metrics_fresh_at = self._now()

    def record_reconnect(self) -> None:
        self._reconnect_count += 1
        self._metrics_fresh_at = self._now()

    def record_activity(self) -> None:
        self._last_activity_at = self._now()
        self._metrics_fresh_at = self._last_activity_at

    def record_invalid_json(self) -> None:
        self._invalid_json_count += 1
        self._metrics_fresh_at = self._now()

    def record_invalid_schema(self) -> None:
        self._invalid_schema_count += 1
        self._metrics_fresh_at = self._now()

    def record_broadcaster_failure(self) -> None:
        self._broadcaster_delivery_failure_count += 1
        self._last_broadcaster_failure_at = self._now()
        self._metrics_fresh_at = self._last_broadcaster_failure_at

    def snapshot(self) -> EventHealthSnapshot:
        return EventHealthSnapshot(
            scope="process",
            consumer_status=self._consumer_status,
            consumer_observed_at=self._consumer_observed_at,
            last_activity_at=self._last_activity_at,
            metrics_fresh_at=self._metrics_fresh_at,
            reconnect_count=self._reconnect_count,
            invalid_json_count=self._invalid_json_count,
            invalid_schema_count=self._invalid_schema_count,
            broadcaster_delivery_failure_count=self._broadcaster_delivery_failure_count,
            last_broadcaster_failure_at=self._last_broadcaster_failure_at,
        )
