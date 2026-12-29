from datetime import UTC, date
from uuid import uuid4

import pytest

from app.services.automation_pilot import (
    PILOT_END_LOCAL_TIME,
    PILOT_INTERVAL_MINUTES,
    PILOT_SLOTS,
    PILOT_START_LOCAL_TIME,
    PILOT_TIMEZONE,
    AutomationPilotError,
    AutomationPilotService,
)


class _PilotSession:
    def __init__(self):
        self.added = []

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        return None

    async def scalar(self, statement):
        return None


@pytest.mark.asyncio
async def test_create_materializes_the_approved_eight_slots_inactive():
    session = _PilotSession()
    pilot = await AutomationPilotService(session).create(
        workspace_id=uuid4(),
        policy_id=uuid4(),
        telegram_channel_id=uuid4(),
        start_date=date(2027, 1, 4),
        end_date=date(2027, 1, 4),
    )

    slots = session.added[1:]
    assert pilot.status == "inactive"
    assert pilot.timezone == PILOT_TIMEZONE
    assert pilot.start_date == pilot.end_date == date(2027, 1, 4)
    assert pilot.starts_at.astimezone(UTC).hour in {4, 5}
    assert pilot.expires_at > pilot.starts_at
    assert pilot.max_slots == 8
    assert pilot.max_daily_publications == 8
    assert pilot.max_total_publications == 8
    assert pilot.max_total_runs == 8
    assert pilot.max_discovery_requests == 8
    assert pilot.max_ai_attempts == 8
    assert pilot.max_products_per_slot == 1
    assert pilot.max_ai_tokens_per_attempt == 6000
    assert pilot.max_daily_ai_tokens == 48_000
    assert pilot.max_total_ai_tokens == 48_000
    assert len(slots) == 8
    assert [slot.local_time for slot in slots] == list(PILOT_SLOTS)
    assert slots[0].local_time == PILOT_START_LOCAL_TIME
    assert slots[-1].local_time < PILOT_END_LOCAL_TIME
    assert all(
        (later.scheduled_for - earlier.scheduled_for).total_seconds()
        == PILOT_INTERVAL_MINUTES * 60
        for earlier, later in zip(slots, slots[1:], strict=True)
    )
    assert len({slot.slot_key for slot in slots}) == 8
    assert all(slot.status == "scheduled" for slot in slots)


@pytest.mark.asyncio
async def test_create_rejects_multi_day_pilot_dates():
    with pytest.raises(AutomationPilotError, match="one calendar date"):
        await AutomationPilotService(_PilotSession()).create(
            workspace_id=uuid4(),
            policy_id=uuid4(),
            telegram_channel_id=uuid4(),
            start_date=date(2027, 1, 4),
            end_date=date(2027, 1, 5),
        )

