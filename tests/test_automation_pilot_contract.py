from datetime import date
from uuid import uuid4

import pytest

from app.services.automation_pilot import (
    PILOT_SLOTS,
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
async def test_create_materializes_the_approved_six_slots_inactive():
    session = _PilotSession()
    pilot = await AutomationPilotService(session).create(
        workspace_id=uuid4(),
        policy_id=uuid4(),
        telegram_channel_id=uuid4(),
        start_date=date(2027, 1, 4),
        end_date=date(2027, 1, 5),
    )

    slots = session.added[1:]
    assert pilot.status == "inactive"
    assert pilot.timezone == PILOT_TIMEZONE
    assert pilot.max_slots == 6
    assert pilot.max_daily_publications == 3
    assert pilot.max_total_publications == 6
    assert pilot.max_ai_tokens_per_attempt == 6000
    assert pilot.max_daily_ai_tokens == 18_000
    assert pilot.max_total_ai_tokens == 36_000
    assert len(slots) == 6
    assert [slot.local_time for slot in slots].count(PILOT_SLOTS[0]) == 2
    assert len({slot.slot_key for slot in slots}) == 6
    assert all(slot.status == "scheduled" for slot in slots)


@pytest.mark.asyncio
async def test_create_rejects_non_consecutive_pilot_dates():
    with pytest.raises(AutomationPilotError, match="consecutive"):
        await AutomationPilotService(_PilotSession()).create(
            workspace_id=uuid4(),
            policy_id=uuid4(),
            telegram_channel_id=uuid4(),
            start_date=date(2027, 1, 4),
            end_date=date(2027, 1, 6),
        )
