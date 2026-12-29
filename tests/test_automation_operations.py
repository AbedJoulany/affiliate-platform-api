from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.core.workspace import WORKSPACE_ID_HEADER
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.services.automation_pilot import AutomationPilotService
from tests.conftest import SessionLocal
from tests.test_api_endpoints import (
    API_PREFIX,
    add_workspace_member,
    register_and_login,
    workspace_auth_headers,
)

RUNS = f"{API_PREFIX}/automation/runs"
RESERVATIONS = f"{API_PREFIX}/automation/ai-reservations"
SUMMARY = f"{API_PREFIX}/automation/ai-budget/summary"
PILOT = f"{API_PREFIX}/automation/pilot"


async def _seed_pilot(workspace_id: str) -> None:
    async with SessionLocal() as session:
        policy = AutomationPolicy(workspace_id=UUID(workspace_id))
        channel = TelegramChannel(
            workspace_id=UUID(workspace_id), telegram_channel_id=f"pilot-{uuid4().hex}"
        )
        session.add_all([policy, channel])
        await session.flush()
        await AutomationPilotService(session).create(
            workspace_id=UUID(workspace_id),
            policy_id=policy.id,
            telegram_channel_id=channel.id,
            start_date=datetime(2027, 1, 4, tzinfo=UTC).date(),
            end_date=datetime(2027, 1, 4, tzinfo=UTC).date(),
        )
        await session.commit()


async def _seed_run_and_reservation(workspace_id: str, *, count: int = 1) -> UUID:
    async with SessionLocal() as session:
        policy = AutomationPolicy(workspace_id=UUID(workspace_id))
        session.add(policy)
        await session.flush()
        run = AutomationRun(
            workspace_id=UUID(workspace_id),
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=datetime.now(UTC).date(),
            scheduled_for=datetime.now(UTC),
            status="completed_with_errors",
            selected_count=count,
        )
        session.add(run)
        await session.flush()
        items = [
            AutomationRunItem(
                run_id=run.id,
                selection_rank=index,
                status="failed",
                generation_state="failed",
                failure_category="test_failure",
            )
            for index in range(1, count + 1)
        ]
        session.add_all(items)
        await session.flush()
        reservation = AutomationAIUsageReservation(
            workspace_id=UUID(workspace_id),
            run_id=run.id,
            run_item_id=items[0].id,
            provider_submission_id=uuid4(),
            provider="openai",
            requested_model="test-model",
            workspace_usage_date=datetime.now(UTC).date(),
            global_usage_date=datetime.now(UTC).date(),
            status="uncertain",
            reserved_tokens=100,
        )
        session.add(reservation)
        await session.commit()
        return reservation.id


async def _seed_all_reservation_states(workspace_id: str) -> None:
    async with SessionLocal() as session:
        policy = AutomationPolicy(workspace_id=UUID(workspace_id))
        session.add(policy)
        await session.flush()
        run = AutomationRun(
            workspace_id=UUID(workspace_id),
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=datetime.now(UTC).date(),
            scheduled_for=datetime.now(UTC),
            status="completed_with_errors",
            selected_count=5,
        )
        session.add(run)
        await session.flush()
        states = (
            ("reserved", 10, None),
            ("submitted", 20, None),
            ("settled", 50, 7),
            ("uncertain", 30, 500),
            ("released", 40, None),
        )
        for rank, (state, reserved, actual_total) in enumerate(states, start=1):
            item = AutomationRunItem(
                run_id=run.id,
                selection_rank=rank,
                status="failed",
                generation_state="failed",
                failure_category="test_failure",
            )
            session.add(item)
            await session.flush()
            session.add(
                AutomationAIUsageReservation(
                    workspace_id=UUID(workspace_id),
                    run_id=run.id,
                    run_item_id=item.id,
                    provider_submission_id=uuid4(),
                    provider="openai",
                    requested_model="test-model",
                    workspace_usage_date=datetime.now(UTC).date(),
                    global_usage_date=datetime.now(UTC).date(),
                    status=state,
                    reserved_tokens=reserved,
                    actual_input_tokens=1 if actual_total is not None else None,
                    actual_output_tokens=actual_total - 1 if actual_total is not None else None,
                    actual_total_tokens=actual_total,
                    usage_complete=state == "settled",
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_automation_operations_require_authentication(client):
    for path in (RUNS, RESERVATIONS, SUMMARY, PILOT):
        response = await client.get(path)
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_automation_operations_require_owner_or_admin(client):
    _, owner_token = await register_and_login(client)
    owner_headers = await workspace_auth_headers(owner_token)
    workspace_id = owner_headers[WORKSPACE_ID_HEADER]
    _, member_token = await register_and_login(client)
    await add_workspace_member(member_token, workspace_id)
    member_headers = {
        "Authorization": f"Bearer {member_token}",
        WORKSPACE_ID_HEADER: workspace_id,
    }

    response = await client.get(RUNS, headers=member_headers)
    assert response.status_code == 403

    response = await client.get(RUNS, headers=owner_headers)
    assert response.status_code == 200
    assert response.json() == {"items": [], "page": 1, "page_size": 25, "total": 0}


@pytest.mark.asyncio
async def test_global_admin_must_explicitly_select_existing_workspace(client):
    _, owner_token = await register_and_login(client)
    owner_headers = await workspace_auth_headers(owner_token)
    workspace_id = owner_headers[WORKSPACE_ID_HEADER]
    _, admin_token = await register_and_login(client, role="admin")

    response = await client.get(
        RUNS,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 403

    response = await client.get(
        RUNS,
        headers={
            "Authorization": f"Bearer {admin_token}",
            WORKSPACE_ID_HEADER: workspace_id,
        },
    )
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_pilot_endpoint_enforces_owner_admin_and_workspace_isolation(client):
    _, owner_token = await register_and_login(client)
    owner_headers = await workspace_auth_headers(owner_token)
    workspace_id = owner_headers[WORKSPACE_ID_HEADER]
    await _seed_pilot(workspace_id)

    owner_response = await client.get(PILOT, headers=owner_headers)
    assert owner_response.status_code == 200
    assert owner_response.json()["timezone"] == "Asia/Jerusalem"
    assert len(owner_response.json()["slots"]) == 8
    assert owner_response.json()["accounting"]["confirmed_publications"] == 0

    _, member_token = await register_and_login(client)
    await add_workspace_member(member_token, workspace_id)
    member_response = await client.get(
        PILOT,
        headers={"Authorization": f"Bearer {member_token}", WORKSPACE_ID_HEADER: workspace_id},
    )
    assert member_response.status_code == 403

    _, admin_token = await register_and_login(client, role="admin")
    admin_response = await client.get(
        PILOT,
        headers={"Authorization": f"Bearer {admin_token}", WORKSPACE_ID_HEADER: workspace_id},
    )
    assert admin_response.status_code == 200

    _, other_token = await register_and_login(client)
    cross_workspace = await client.get(
        PILOT,
        headers={
            "Authorization": f"Bearer {other_token}",
            WORKSPACE_ID_HEADER: workspace_id,
        },
    )
    assert cross_workspace.status_code == 403
    assert "pilot-a" not in cross_workspace.text


@pytest.mark.asyncio
async def test_run_and_reservation_reads_are_workspace_scoped(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_run_and_reservation(headers[WORKSPACE_ID_HEADER], count=2)

    response = await client.get(RESERVATIONS, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    row = body["items"][0]
    assert row["status"] == "uncertain"
    assert "provider_submission_id" not in row
    assert "generated_content" not in row

    response = await client.get(f"{RESERVATIONS}/{reservation_id}", headers=headers)
    assert response.status_code == 200

    _, other_token = await register_and_login(client)
    other_headers = await workspace_auth_headers(other_token)
    response = await client.get(f"{RESERVATIONS}/{reservation_id}", headers=other_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_run_detail_items_are_bounded_and_deterministic(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_run_and_reservation(headers[WORKSPACE_ID_HEADER], count=2)
    async with SessionLocal() as session:
        reservation = await session.get(AutomationAIUsageReservation, reservation_id)
        run_id = reservation.run_id

    response = await client.get(
        f"{RUNS}/{run_id}",
        headers=headers,
        params={"item_page": 1, "item_page_size": 1},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["item_page"] == 1
    assert body["item_page_size"] == 1
    assert body["item_total"] == 2
    assert len(body["items"]) == 1


@pytest.mark.asyncio
async def test_budget_summary_distinguishes_uncertain_and_released_usage(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    reservation_id = await _seed_run_and_reservation(headers[WORKSPACE_ID_HEADER])
    async with SessionLocal() as session:
        released = await session.get(AutomationAIUsageReservation, reservation_id)
        released.status = "released"
        await session.commit()

    response = await client.get(SUMMARY, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["released"]["requests"] == 1
    assert body["accounted"] == {"requests": 0, "tokens": 0}
    assert body["remaining_workspace_requests"] is None


@pytest.mark.asyncio
async def test_budget_summary_matches_enforcement_accounting_for_all_states(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    await _seed_all_reservation_states(headers[WORKSPACE_ID_HEADER])

    response = await client.get(SUMMARY, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["reserved"] == {"requests": 1, "tokens": 10}
    assert body["submitted"] == {"requests": 1, "tokens": 20}
    assert body["settled"] == {"requests": 1, "tokens": 7}
    assert body["uncertain"] == {"requests": 1, "tokens": 500}
    assert body["released"] == {"requests": 1, "tokens": 40}
    assert body["accounted"] == {"requests": 4, "tokens": 537}


@pytest.mark.asyncio
async def test_invalid_date_range_is_rejected(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    response = await client.get(
        RUNS,
        headers=headers,
        params={"created_from": "2026-12-02T00:00:00Z", "created_to": "2026-12-01T00:00:00Z"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_supported_filters_and_page_bounds_are_validated(client):
    _, token = await register_and_login(client)
    headers = await workspace_auth_headers(token)
    response = await client.get(
        RESERVATIONS,
        headers=headers,
        params={"provider": "unsupported"},
    )
    assert response.status_code == 422

    response = await client.get(RUNS, headers=headers, params={"page_size": 101})
    assert response.status_code == 422

