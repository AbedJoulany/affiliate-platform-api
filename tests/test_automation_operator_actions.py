from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from app.core.workspace import WORKSPACE_ID_HEADER
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_operations import (
    AutomationAIReservationReview,
    AutomationOperatorAuditEvent,
)
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from tests.conftest import SessionLocal
from tests.test_api_endpoints import (
    API_PREFIX,
    register_and_login,
    workspace_auth_headers,
)

RESERVATIONS = f"{API_PREFIX}/automation/ai-reservations"
AUDIT = f"{API_PREFIX}/automation/audit-events"


async def _seed_reservation(workspace_id: str, status: str = "reserved") -> UUID:
    async with SessionLocal() as session:
        policy = await session.scalar(
            select(AutomationPolicy).where(
                AutomationPolicy.workspace_id == UUID(workspace_id)
            )
        )
        if policy is None:
            policy = AutomationPolicy(workspace_id=UUID(workspace_id))
            session.add(policy)
            await session.flush()
        run_number = int(
            await session.scalar(
                select(func.count(AutomationRun.id)).where(
                    AutomationRun.workspace_id == UUID(workspace_id),
                    AutomationRun.policy_id == policy.id,
                )
            )
            or 0
        )
        run = AutomationRun(
            workspace_id=UUID(workspace_id),
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=datetime.now(UTC).date() + timedelta(days=run_number),
            scheduled_for=datetime.now(UTC) + timedelta(days=run_number),
            status="running",
            selected_count=1,
        )
        session.add(run)
        await session.flush()
        item = AutomationRunItem(
            run_id=run.id,
            selection_rank=1,
            status="generating",
            generation_state="started",
        )
        session.add(item)
        await session.flush()
        reservation = AutomationAIUsageReservation(
            workspace_id=UUID(workspace_id),
            run_id=run.id,
            run_item_id=item.id,
            provider_submission_id=uuid4(),
            provider="openai",
            requested_model="test-model",
            workspace_usage_date=datetime.now(UTC).date(),
            global_usage_date=datetime.now(UTC).date(),
            status=status,
            reserved_tokens=100,
        )
        session.add(reservation)
        await session.commit()
        return reservation.id


@pytest.mark.asyncio
async def test_release_is_atomic_idempotent_and_audited(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER])

    response = await client.post(
        f"{RESERVATIONS}/{reservation_id}/release",
        headers=headers,
        json={"reason": "cancelled before provider submission", "idempotency_key": "release-1"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "released"

    repeated = await client.post(
        f"{RESERVATIONS}/{reservation_id}/release",
        headers=headers,
        json={"reason": "same logical action", "idempotency_key": "release-2"},
    )
    assert repeated.status_code == 200
    audit = await client.get(AUDIT, headers=headers)
    assert audit.status_code == 200
    assert audit.json()["total"] == 1
    assert audit.json()["items"][0]["action"] == "reservation_release"


@pytest.mark.asyncio
async def test_release_rejects_submitted_and_uncertain_reservations(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER])
    for status in ("submitted", "uncertain", "settled", "released"):
        async with SessionLocal() as session:
            reservation = await session.get(AutomationAIUsageReservation, reservation_id)
            reservation.status = status
            if status == "settled":
                reservation.usage_complete = True
                reservation.actual_input_tokens = 40
                reservation.actual_output_tokens = 60
                reservation.actual_total_tokens = 100
            await session.commit()
        response = await client.post(
            f"{RESERVATIONS}/{reservation_id}/release",
            headers=headers,
            json={"reason": "operator requested release"},
        )
        assert response.status_code == 409


@pytest.mark.asyncio
async def test_review_preserves_uncertain_accounting_and_is_idempotent(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER], "uncertain")

    response = await client.post(
        f"{RESERVATIONS}/{reservation_id}/review",
        headers=headers,
        json={"note": "verified provider outcome manually", "idempotency_key": "review-1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "uncertain"
    assert body["review_note"] == "verified provider outcome manually"
    assert body["reviewed_by_id"]

    repeated = await client.post(
        f"{RESERVATIONS}/{reservation_id}/review",
        headers=headers,
        json={"note": "verified provider outcome manually", "idempotency_key": "review-2"},
    )
    assert repeated.status_code == 200
    conflict = await client.post(
        f"{RESERVATIONS}/{reservation_id}/review",
        headers=headers,
        json={"note": "different note"},
    )
    assert conflict.status_code == 409


@pytest.mark.asyncio
async def test_operator_actions_are_owner_only_and_workspace_scoped(client):
    _, owner_token = await register_and_login(client)
    owner_headers = await workspace_auth_headers(owner_token)
    reservation_id = await _seed_reservation(owner_headers[WORKSPACE_ID_HEADER])
    _, member_token = await register_and_login(client)
    member_headers = {
        "Authorization": f"Bearer {member_token}",
        WORKSPACE_ID_HEADER: owner_headers[WORKSPACE_ID_HEADER],
    }
    denied = await client.post(
        f"{RESERVATIONS}/{reservation_id}/release",
        headers=member_headers,
        json={"reason": "not allowed"},
    )
    assert denied.status_code == 403

    _, other_token = await register_and_login(client)
    other_headers = await workspace_auth_headers(other_token)
    hidden = await client.post(
        f"{RESERVATIONS}/{reservation_id}/release",
        headers=other_headers,
        json={"reason": "not allowed"},
    )
    assert hidden.status_code == 404


@pytest.mark.asyncio
async def test_action_payloads_are_bounded(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER])
    response = await client.post(
        f"{RESERVATIONS}/{reservation_id}/release",
        headers=headers,
        json={"reason": "x" * 1001},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_audit_filters_pagination_and_isolation(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    workspace_id = headers[WORKSPACE_ID_HEADER]
    release_id = await _seed_reservation(workspace_id)
    uncertain_id = await _seed_reservation(workspace_id, status="uncertain")

    released = await client.post(
        f"{RESERVATIONS}/{release_id}/release",
        headers=headers,
        json={"reason": "release for audit filtering"},
    )
    reviewed = await client.post(
        f"{RESERVATIONS}/{uncertain_id}/review",
        headers=headers,
        json={"note": "review for audit filtering"},
    )
    assert released.status_code == 200
    assert reviewed.status_code == 200

    async with SessionLocal() as session:
        fixed_time = datetime(2026, 1, 1, tzinfo=UTC)
        await session.execute(
            update(AutomationOperatorAuditEvent).where(
                AutomationOperatorAuditEvent.workspace_id == UUID(workspace_id)
            ).values(occurred_at=fixed_time)
        )
        await session.commit()

    all_events = await client.get(AUDIT, headers=headers)
    assert all_events.status_code == 200
    assert all_events.json()["total"] == 2
    assert [item["id"] for item in all_events.json()["items"]] == sorted(
        [item["id"] for item in all_events.json()["items"]], reverse=True
    )

    first_page = await client.get(AUDIT, headers=headers, params={"page_size": 1})
    second_page = await client.get(
        AUDIT, headers=headers, params={"page": 2, "page_size": 1}
    )
    assert first_page.json()["total"] == 2
    assert len(first_page.json()["items"]) == 1
    assert len(second_page.json()["items"]) == 1
    assert first_page.json()["items"][0]["id"] != second_page.json()["items"][0]["id"]

    assert (
        await client.get(
            AUDIT, headers=headers, params={"action": "reservation_release"}
        )
    ).json()["total"] == 1
    assert (
        await client.get(
            AUDIT,
            headers=headers,
            params={"target_reservation_id": str(release_id)},
        )
    ).json()["total"] == 1
    assert (
        await client.get(
            AUDIT,
            headers=headers,
            params={"created_from": "2026-01-01T00:00:00Z", "created_to": "2026-01-01T23:59:59Z"},
        )
    ).json()["total"] == 2

    other_token = (await register_and_login(client))[1]
    other_headers = await workspace_auth_headers(other_token)
    hidden = await client.get(
        AUDIT,
        headers=other_headers,
        params={"target_reservation_id": str(release_id)},
    )
    assert hidden.status_code == 200
    assert hidden.json()["total"] == 0

    assert (
        await client.get(AUDIT, headers=headers, params={"outcome": "rejected"})
    ).status_code == 422


@pytest.mark.asyncio
async def test_operator_actions_have_no_generation_or_queue_side_effects(client, monkeypatch):
    generation = AsyncMock(side_effect=AssertionError("generation must not run"))
    queue_create = AsyncMock(side_effect=AssertionError("queue creation must not run"))
    monkeypatch.setattr(
        "app.services.automation_content.AutomationContentGenerationService.preview_for_run",
        generation,
    )
    monkeypatch.setattr("app.services.queue.QueueService.create", queue_create)

    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    release_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER])
    review_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER], status="uncertain")

    assert (
        await client.post(
            f"{RESERVATIONS}/{release_id}/release",
            headers=headers,
            json={"reason": "side-effect safety"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"{RESERVATIONS}/{review_id}/review",
            headers=headers,
            json={"note": "side-effect safety"},
        )
    ).status_code == 200
    generation.assert_not_awaited()
    queue_create.assert_not_awaited()
    assert (
        await client.get(AUDIT, headers=headers, params={"page_size": 101})
    ).status_code == 422
    assert (
        await client.get(
            AUDIT,
            headers=headers,
            params={
                "created_from": "2026-01-02T00:00:00Z",
                "created_to": "2026-01-01T00:00:00Z",
            },
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_release_rolls_back_when_audit_insert_fails(client, monkeypatch):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(headers[WORKSPACE_ID_HEADER])

    def fail_audit_insert(*args, **kwargs):
        raise RuntimeError("audit insert failed")

    monkeypatch.setattr(
        "app.services.automation_operations.AutomationOperatorAuditEvent",
        fail_audit_insert,
    )
    with pytest.raises(RuntimeError, match="audit insert failed"):
        await client.post(
            f"{RESERVATIONS}/{reservation_id}/release",
            headers=headers,
            json={"reason": "operator requested release"},
        )
    async with SessionLocal() as session:
        reservation = await session.get(AutomationAIUsageReservation, reservation_id)
        assert reservation.status == "reserved"
        assert (
            await session.scalar(
                select(AutomationOperatorAuditEvent).where(
                    AutomationOperatorAuditEvent.target_reservation_id == reservation_id
                )
            )
            is None
        )
@pytest.mark.asyncio
async def test_review_rolls_back_when_audit_insert_fails(client, monkeypatch):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_reservation(
        headers[WORKSPACE_ID_HEADER], status="uncertain"
    )

    def fail_audit_insert(*args, **kwargs):
        raise RuntimeError("audit insert failed")

    monkeypatch.setattr(
        "app.services.automation_operations.AutomationOperatorAuditEvent",
        fail_audit_insert,
    )
    with pytest.raises(RuntimeError, match="audit insert failed"):
        await client.post(
            f"{RESERVATIONS}/{reservation_id}/review",
            headers=headers,
            json={"note": "operator checked provider outcome"},
        )

    async with SessionLocal() as session:
        reservation = await session.get(AutomationAIUsageReservation, reservation_id)
        assert reservation.status == "uncertain"
        assert (
            await session.scalar(
                select(AutomationAIReservationReview).where(
                    AutomationAIReservationReview.reservation_id == reservation_id
                )
            )
            is None
        )

