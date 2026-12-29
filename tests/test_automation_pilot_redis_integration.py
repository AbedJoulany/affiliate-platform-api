"""Real Redis fencing coverage for the pilot authorization boundary."""

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from redis import asyncio as redis

from app.core.config import Settings
from app.services import automation_execution_gate as gate

REDIS_URL = os.environ.get("CELERY_BROKER_URL", "")
pytestmark = pytest.mark.skipif(not REDIS_URL, reason="Requires isolated Redis")


def _settings() -> Settings:
    return Settings(
        automation_execution_enabled=True,
        automation_emergency_stop=False,
        automation_workspace_activation_enabled=True,
        automation_ai_budget_enabled=True,
        broker_url=REDIS_URL,
    )


def _pilot():
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid4(),
        workspace_id=uuid4(),
        policy_id=uuid4(),
        telegram_channel_id=uuid4(),
        start_date=now.date(),
        starts_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(hours=1),
        status="active",
        lifecycle_state="armed",
        eligibility_mode="owner_cost_acceptance",
        cost_authorization_hash="redis-integration-authorization",
        max_slots=8,
        max_discovery_requests=8,
        max_ai_attempts=8,
        max_ai_tokens_per_attempt=6000,
        max_total_ai_tokens=48000,
        max_total_publications=8,
    )


@pytest.mark.asyncio
async def test_real_redis_pilot_scope_is_atomic_and_revocable(monkeypatch):
    client = redis.from_url(REDIS_URL, decode_responses=True)
    pilot = _pilot()
    key = gate.pilot_execution_latch_key(pilot.id)
    monkeypatch.setattr(gate, "_runtime_redis", client)
    monkeypatch.setattr(gate, "get_settings", _settings)
    try:
        await client.delete(key)
        assert await gate.arm_pilot_execution(pilot, policy_revision=1)
        assert await gate.pilot_execution_permitted(pilot, policy_revision=1)
        assert not await gate.pilot_execution_permitted(pilot, policy_revision=2)
        assert await gate.revoke_pilot_execution(pilot.id)
        assert not await gate.pilot_execution_permitted(pilot, policy_revision=1)
    finally:
        await client.delete(key)
        await client.aclose()
