"""Focused Phase 10.2 event and health telemetry coverage."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from app.events.broadcaster import EventBroadcaster
from app.events.consumer import EventConsumer
from app.events.health import EventHealthMetrics
from app.events.schemas import QUEUE_STATUS_CHANGED, QueueEventEnvelope
from app.schemas.health import WorkerHealthResponse
from app.services.dashboard import DashboardService
from tests.test_api_endpoints import API_PREFIX, register_and_login, workspace_auth_headers


class FakePubSub:
    def __init__(self) -> None:
        self.messages: asyncio.Queue[dict | None] = asyncio.Queue()
        self.subscribed = False

    async def subscribe(self, *_channels: str) -> None:
        self.subscribed = True

    async def unsubscribe(self, *_channels: str) -> None:
        return None

    async def get_message(self, **_kwargs: object) -> dict | None:
        try:
            return await asyncio.wait_for(self.messages.get(), timeout=0.05)
        except TimeoutError:
            return None

    async def aclose(self) -> None:
        return None


class FakeRedis:
    def __init__(self, pubsub: FakePubSub) -> None:
        self.pubsub_instance = pubsub

    def pubsub(self) -> FakePubSub:
        return self.pubsub_instance


def _event() -> QueueEventEnvelope:
    return QueueEventEnvelope(
        event=QUEUE_STATUS_CHANGED,
        version=1,
        id="01J9Z8H5F9T4S1R7D8P2K3M4N5",
        occurred_at=datetime(2026, 8, 7, 9, 40, 12, 483000, tzinfo=UTC),
        workspace_id=None,
        queue_id="6f9c2e34-2b1a-4b2e-9f0a-1234567890ab",
        data={"queue_id": "6f9c2e34-2b1a-4b2e-9f0a-1234567890ab"},
    )


async def _wait_until(predicate) -> None:
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met")


@pytest.mark.asyncio
async def test_consumer_records_connection_activity_and_bad_payload_categories():
    metrics = EventHealthMetrics()
    pubsub = FakePubSub()
    consumer = EventConsumer(
        FakeRedis(pubsub),
        EventBroadcaster(metrics),
        metrics=metrics,
        poll_timeout_seconds=0.01,
    )

    await consumer.start()
    await _wait_until(lambda: pubsub.subscribed)
    pubsub.messages.put_nowait({"type": "message", "data": "not-json{"})
    pubsub.messages.put_nowait({"type": "message", "data": '{"event":"wrong"}'})
    pubsub.messages.put_nowait(
        {"type": "message", "data": _event().model_dump_json()}
    )
    await _wait_until(lambda: metrics.snapshot().last_activity_at is not None)
    await consumer.stop()

    snapshot = metrics.snapshot()
    assert snapshot.consumer_status == "unavailable"
    assert snapshot.invalid_json_count == 1
    assert snapshot.invalid_schema_count == 1
    assert snapshot.reconnect_count == 0


@pytest.mark.asyncio
async def test_broadcaster_failure_is_counted_without_interrupting_delivery():
    metrics = EventHealthMetrics()
    broadcaster = EventBroadcaster(metrics)
    received: list[QueueEventEnvelope] = []

    async def broken(_event: QueueEventEnvelope) -> None:
        raise RuntimeError("subscriber failed")

    async def healthy(event: QueueEventEnvelope) -> None:
        received.append(event)

    broadcaster.subscribe(broken)
    broadcaster.subscribe(healthy)
    await broadcaster.publish(_event())

    assert received == [_event()]
    assert metrics.snapshot().broadcaster_delivery_failure_count == 1


@pytest.mark.asyncio
async def test_dashboard_health_marks_missing_scheduler_and_event_activity_unavailable():
    metrics = EventHealthMetrics()
    with (
        patch("app.services.dashboard.get_event_health_metrics", return_value=metrics),
        patch(
            "app.services.dashboard.WorkerHealthService.check",
            new=AsyncMock(
                return_value=WorkerHealthResponse(
                    status="degraded", last_heartbeat_at=None
                )
            ),
        ),
    ):
        # The response model can be checked without touching the database by
        # constructing the service and invoking only its health projection.
        health = await DashboardService._health_snapshot(DashboardService.__new__(DashboardService))

    assert health.worker.status == "stale"
    assert health.scheduler.status == "unavailable"
    assert health.events.scope == "process"
    assert health.events.consumer.status == "unavailable"
    assert health.events.last_activity.status == "unavailable"
    assert health.events.reconnect_count == 0


@pytest.mark.asyncio
async def test_dashboard_exposes_health_only_through_authorized_workspace_route(
    client,
):
    _, token = await register_and_login(client, role="user")
    headers = await workspace_auth_headers(token)
    with patch(
        "app.services.dashboard.WorkerHealthService.check",
        new=AsyncMock(
            return_value=WorkerHealthResponse(
                status="unknown", last_heartbeat_at=None
            )
        ),
    ):
        response = await client.get(f"{API_PREFIX}/dashboard", headers=headers)

    assert response.status_code == 200
    health = response.json()["health"]
    assert health["worker"]["status"] == "unavailable"
    assert health["scheduler"]["status"] == "unavailable"
    assert health["events"]["scope"] == "process"
