from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from redis.exceptions import RedisError

from app.core.config import Settings
from app.services import automation_execution_gate as gate
from app.worker.celery_app import build_beat_schedule


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.set_calls: list[dict] = []

    async def get(self, key: str):
        return self.values.get(key)

    async def set(self, key: str, value: str, *, ex: int, nx: bool):
        self.set_calls.append({"key": key, "value": value, "ex": ex, "nx": nx})
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete(self, key: str):
        self.values.pop(key, None)
        return 1


def _settings() -> Settings:
    return Settings(
        automation_execution_enabled=True,
        automation_emergency_stop=False,
        automation_workspace_activation_enabled=True,
        automation_ai_budget_enabled=True,
    )


def _pilot(*, pilot_id=None, expires_at=None):
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=pilot_id or uuid4(),
        workspace_id=uuid4(),
        policy_id=uuid4(),
        telegram_channel_id=uuid4(),
        start_date=now.date(),
        starts_at=now - timedelta(minutes=1),
        expires_at=expires_at or now + timedelta(hours=12),
        status="active",
        lifecycle_state="armed",
        eligibility_mode="owner_cost_acceptance",
        cost_authorization_hash="authorization-hash",
        max_slots=8,
        max_discovery_requests=8,
        max_ai_attempts=8,
        max_ai_tokens_per_attempt=6000,
        max_total_ai_tokens=48000,
        max_total_publications=8,
    )


@pytest.mark.asyncio
async def test_pilot_latch_is_exactly_scoped_and_revocable(monkeypatch):
    client = FakeRedis()
    monkeypatch.setattr(gate, "_runtime_redis", client)
    monkeypatch.setattr(gate, "get_settings", _settings)
    pilot = _pilot()

    assert await gate.arm_pilot_execution(pilot, policy_revision=4)
    assert client.set_calls[-1]["nx"] is True
    assert await gate.pilot_execution_permitted(pilot, policy_revision=4)

    # A changed policy revision or scope cannot reuse the old authorization.
    assert not await gate.pilot_execution_permitted(pilot, policy_revision=5)
    assert not await gate.arm_pilot_execution(pilot, policy_revision=5)
    assert await gate.revoke_pilot_execution(pilot.id)
    assert not await gate.pilot_execution_permitted(pilot, policy_revision=4)


@pytest.mark.asyncio
async def test_pilot_latch_fails_closed_when_redis_is_unavailable(monkeypatch):
    class BrokenRedis(FakeRedis):
        async def get(self, _key):
            raise RedisError("unavailable")

        async def set(self, *_args, **_kwargs):
            raise RedisError("unavailable")

        async def delete(self, _key):
            raise RedisError("unavailable")

    monkeypatch.setattr(gate, "_runtime_redis", BrokenRedis())
    monkeypatch.setattr(gate, "get_settings", _settings)
    pilot = _pilot()

    assert not await gate.arm_pilot_execution(pilot, policy_revision=1)
    assert not await gate.pilot_execution_permitted(pilot, policy_revision=1)
    assert not await gate.revoke_pilot_execution(pilot.id)


def test_pilot_beat_schedule_has_no_unscoped_provider_tasks():
    settings = SimpleNamespace(
        automation_bounded_mode_enabled=False,
        automation_pilot_mode_enabled=True,
    )

    schedule = build_beat_schedule(settings)

    assert set(schedule) == {"worker-heartbeat", "dispatch-due-automations"}
