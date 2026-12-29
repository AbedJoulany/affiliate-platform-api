from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis import asyncio as redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Positive latch: absent or unreadable means automation stays stopped. Deleting
# it stops work at the next check boundary; in-flight provider calls are not cancelled.
AUTOMATION_EXECUTION_LATCH_KEY = "product-a:automation:execution-enabled"
AUTOMATION_EXECUTION_LATCH_VALUE = "enabled"
PILOT_EXECUTION_LATCH_PREFIX = "product-a:pilot:execution:"

# The legacy constant remains a test-compatible hook; production capability is
# controlled by the explicit server-side setting and remains false by default.
# Keep the shared availability calculation here so policy inspection and
# orchestration do not import each other.
WORKSPACE_ACTIVATION_IMPLEMENTED = False
AI_BUDGET_ENFORCEMENT_IMPLEMENTED = True

_runtime_redis: Any | None = None


class AutomationExecutionStopped(RuntimeError):
    """Raised when the runtime stop check or saved policy blocks a run."""


class AutomationRunOwnershipLost(RuntimeError):
    """Raised when a worker no longer holds the active durable run lease."""


async def dispose_runtime_redis() -> None:
    """Close the latch client before a Celery task's event loop is discarded."""
    global _runtime_redis

    client = _runtime_redis
    _runtime_redis = None
    if client is not None:
        await client.aclose()


def automation_execution_available(settings: Settings | None = None) -> bool:
    current = settings or get_settings()
    return bool(
        current.automation_execution_enabled
        and not current.automation_emergency_stop
        and (WORKSPACE_ACTIVATION_IMPLEMENTED or current.automation_workspace_activation_enabled)
        and AI_BUDGET_ENFORCEMENT_IMPLEMENTED
    )


async def automation_side_effect_permitted() -> bool:
    return await automation_execution_permitted(automation_execution_available())


def pilot_execution_latch_key(pilot_id: UUID) -> str:
    """Return the internal, pilot-scoped execution latch key."""
    return f"{PILOT_EXECUTION_LATCH_PREFIX}{pilot_id}"


def _pilot_latch_payload(pilot: Any, policy_revision: int) -> dict[str, Any]:
    """Build the complete authorization scope stored in Redis.

    Redis is only a short-lived runtime fence. The persisted pilot and policy
    records remain authoritative and are checked at every provider boundary.
    """
    return {
        "pilot_id": str(pilot.id),
        "workspace_id": str(pilot.workspace_id),
        "policy_id": str(pilot.policy_id),
        "policy_revision": int(policy_revision),
        "telegram_channel_id": str(pilot.telegram_channel_id),
        "start_date": pilot.start_date.isoformat(),
        "starts_at": pilot.starts_at.astimezone(UTC).isoformat(),
        "expires_at": pilot.expires_at.astimezone(UTC).isoformat(),
        "eligibility_mode": pilot.eligibility_mode,
        "cost_authorization_hash": pilot.cost_authorization_hash or "",
        "limits": {
            "max_slots": pilot.max_slots,
            "max_discovery_requests": pilot.max_discovery_requests,
            "max_ai_attempts": pilot.max_ai_attempts,
            "max_ai_tokens_per_attempt": pilot.max_ai_tokens_per_attempt,
            "max_total_ai_tokens": pilot.max_total_ai_tokens,
            "max_total_publications": pilot.max_total_publications,
        },
    }


def _pilot_latch_ttl(pilot: Any, now: datetime) -> int:
    expires_at = pilot.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return max(1, int((expires_at.astimezone(UTC) - now.astimezone(UTC)).total_seconds()))


async def arm_pilot_execution(
    pilot: Any, *, policy_revision: int, now: datetime | None = None
) -> bool:
    """Atomically arm exactly one pilot scope; fail closed on Redis errors."""
    moment = now or datetime.now(UTC)
    if not automation_execution_available() or pilot.status != "active":
        return False
    if pilot.expires_at.astimezone(UTC) <= moment.astimezone(UTC):
        return False
    payload = json.dumps(
        _pilot_latch_payload(pilot, policy_revision), sort_keys=True, separators=(",", ":")
    )
    try:
        client = await _get_runtime_redis()
        key = pilot_execution_latch_key(pilot.id)
        existing = await client.get(key)
        if existing is not None:
            return existing == payload
        return bool(
            await client.set(
                key,
                payload,
                ex=_pilot_latch_ttl(pilot, moment),
                nx=True,
            )
        )
    except (RedisError, TimeoutError, OSError, ConnectionError):
        logger.warning("Pilot execution latch arm failed; execution remains disabled")
        return False


async def pilot_execution_permitted(
    pilot: Any, *, policy_revision: int, now: datetime | None = None
) -> bool:
    """Check the exact pilot fence plus the persisted and host safety gates."""
    moment = now or datetime.now(UTC)
    if not automation_execution_available():
        return False
    if pilot.status != "active" or pilot.lifecycle_state not in {"armed", "running"}:
        return False
    starts_at = pilot.starts_at.astimezone(UTC)
    expires_at = pilot.expires_at.astimezone(UTC)
    if moment.astimezone(UTC) < starts_at or moment.astimezone(UTC) >= expires_at:
        return False
    expected = json.dumps(
        _pilot_latch_payload(pilot, policy_revision), sort_keys=True, separators=(",", ":")
    )
    try:
        client = await _get_runtime_redis()
        return await client.get(pilot_execution_latch_key(pilot.id)) == expected
    except (RedisError, TimeoutError, OSError, ConnectionError):
        logger.warning("Pilot execution latch check failed; execution remains disabled")
        return False


async def revoke_pilot_execution(pilot_id: UUID) -> bool:
    """Remove a pilot fence; Redis failure is reported so callers can roll back."""
    try:
        client = await _get_runtime_redis()
        await client.delete(pilot_execution_latch_key(pilot_id))
        return True
    except (RedisError, TimeoutError, OSError, ConnectionError):
        logger.warning("Pilot execution latch revoke failed; closeout remains uncommitted")
        return False


async def _get_runtime_redis():
    global _runtime_redis
    if _runtime_redis is None:
        settings = get_settings()
        _runtime_redis = redis.from_url(
            settings.broker_url,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
            decode_responses=True,
        )
    return _runtime_redis


async def automation_execution_permitted(available: bool) -> bool:
    """Check the fail-closed runtime latch at each automation side-effect boundary."""
    if not available:
        return False

    global _runtime_redis
    try:
        client = await _get_runtime_redis()
        return (
            await client.get(AUTOMATION_EXECUTION_LATCH_KEY)
            == AUTOMATION_EXECUTION_LATCH_VALUE
        )
    except (RedisError, TimeoutError, OSError, ConnectionError):
        logger.warning("Automation execution stop check failed; execution remains disabled")
        return False
