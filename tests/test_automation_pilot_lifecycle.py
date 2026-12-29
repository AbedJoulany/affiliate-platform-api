from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import uuid4

from app.services.automation_pilot_lifecycle import (
    OWNER_COST_LIMITS,
    AutomationPilotLifecycleService,
    owner_cost_authorization_is_valid,
)


def _authorized_pilot():
    workspace_id = uuid4()
    policy_id = uuid4()
    channel_id = uuid4()
    start_date = date(2027, 1, 4)
    pilot = SimpleNamespace(
        eligibility_mode="owner_cost_acceptance",
        cost_authorized_by_id=uuid4(),
        cost_authorized_at=datetime.now(UTC),
        cost_authorization_note="Owner accepted the bounded pilot cost limits.",
        cost_authorization_limits=dict(OWNER_COST_LIMITS),
        cost_authorization_hash=AutomationPilotLifecycleService._authorization_hash(
            workspace_id=workspace_id,
            policy_id=policy_id,
            telegram_channel_id=channel_id,
            start_date=start_date,
            eligibility_mode="owner_cost_acceptance",
        ),
        workspace_id=workspace_id,
        policy_id=policy_id,
        telegram_channel_id=channel_id,
        start_date=start_date,
    )
    return pilot


def test_owner_cost_authorization_is_bounded_and_auditable():
    assert owner_cost_authorization_is_valid(_authorized_pilot())


def test_owner_cost_authorization_rejects_changed_limits_or_target():
    pilot = _authorized_pilot()
    pilot.cost_authorization_limits["max_slots"] = 9
    assert not owner_cost_authorization_is_valid(pilot)

    pilot = _authorized_pilot()
    pilot.telegram_channel_id = uuid4()
    assert not owner_cost_authorization_is_valid(pilot)


def test_verified_free_tier_is_not_conflated_with_owner_cost_acceptance():
    pilot = _authorized_pilot()
    pilot.eligibility_mode = "verified_free_tier"
    assert not owner_cost_authorization_is_valid(pilot)
