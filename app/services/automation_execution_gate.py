from __future__ import annotations

import logging
from typing import Any

from redis import asyncio as redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Positive latch: absent or unreadable means automation stays stopped. Deleting
# it stops work at the next check boundary; in-flight provider calls are not cancelled.
AUTOMATION_EXECUTION_LATCH_KEY = "product-a:automation:execution-enabled"
AUTOMATION_EXECUTION_LATCH_VALUE = "enabled"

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


async def automation_execution_permitted(available: bool) -> bool:
    """Check the fail-closed runtime latch at each automation side-effect boundary."""
    if not available:
        return False

    global _runtime_redis
    try:
        if _runtime_redis is None:
            settings = get_settings()
            _runtime_redis = redis.from_url(
                settings.broker_url,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
                decode_responses=True,
            )
        return (
            await _runtime_redis.get(AUTOMATION_EXECUTION_LATCH_KEY)
            == AUTOMATION_EXECUTION_LATCH_VALUE
        )
    except (RedisError, TimeoutError, OSError, ConnectionError):
        logger.warning("Automation execution stop check failed; execution remains disabled")
        return False
