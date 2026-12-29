from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import HttpWorkspaceId
from app.auth.dependencies import CurrentUser
from app.core.database import get_db
from app.schemas.automation_content import (
    AutomationContentPreviewRequest,
    AutomationContentPreviewResponse,
)
from app.schemas.automation_discovery import AutomationDiscoveryPreviewResponse
from app.schemas.automation_operations import (
    AutomationAuditEventListResponse,
    AutomationAuditEventQuery,
    AutomationBudgetSummary,
    AutomationPilotActionRequest,
    AutomationPilotConfigureRequest,
    AutomationPilotRead,
    AutomationPilotValidationRead,
    AutomationReservationActionRequest,
    AutomationReservationListResponse,
    AutomationReservationQuery,
    AutomationReservationRead,
    AutomationReservationReviewRequest,
    AutomationRunDetailResponse,
    AutomationRunListResponse,
    AutomationRunQuery,
)
from app.schemas.automation_policy import (
    AutomationActivationRequest,
    AutomationPolicyPatch,
    AutomationPolicyRead,
    TelegramAttemptRead,
    TelegramAttemptResolutionRead,
    TelegramAttemptResolutionRequest,
)
from app.schemas.automation_queue import (
    AutomationQueuePrepareRequest,
    AutomationQueuePrepareResponse,
)
from app.services.automation_activation import AutomationActivationService
from app.services.automation_content import AutomationContentGenerationService
from app.services.automation_discovery import AutomationDiscoveryService
from app.services.automation_operations import AutomationOperationsService
from app.services.automation_pilot_lifecycle import AutomationPilotLifecycleService
from app.services.automation_policy import AutomationPolicyService
from app.services.automation_queue import AutomationQueueService
from app.services.exceptions import NotFoundError

router = APIRouter()


@router.post("/activation/enable", response_model=AutomationPolicyRead)
async def enable_automation(
    payload: AutomationActivationRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPolicyRead:
    await AutomationActivationService(db).enable(current_user, workspace_id, payload)
    return await AutomationPolicyService(db).get(current_user, workspace_id)


@router.post("/activation/disable", response_model=AutomationPolicyRead)
async def disable_automation(
    payload: AutomationActivationRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPolicyRead:
    await AutomationActivationService(db).disable(current_user, workspace_id, payload)
    return await AutomationPolicyService(db).get(current_user, workspace_id)


@router.post(
    "/telegram-attempts/{attempt_id}/resolve",
    response_model=TelegramAttemptResolutionRead,
)
async def resolve_telegram_attempt(
    attempt_id: UUID,
    payload: TelegramAttemptResolutionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TelegramAttemptResolutionRead:
    result = await AutomationActivationService(db).resolve_telegram_attempt(
        current_user, workspace_id, attempt_id, payload
    )
    return TelegramAttemptResolutionRead.model_validate(result)


@router.get("/telegram-attempts/unresolved", response_model=list[TelegramAttemptRead])
async def list_unresolved_telegram_attempts(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[TelegramAttemptRead]:
    attempts = await AutomationActivationService(db).list_telegram_attempts(
        current_user, workspace_id
    )
    return [
        TelegramAttemptRead(
            id=item.id,
            workspace_id=workspace_id,
            queue_id=item.queue_id,
            attempt_number=item.attempt_number,
            status=item.status,
            occurred_at=item.occurred_at,
            content_hash=item.content_hash,
        )
        for item in attempts
    ]


@router.get("/runs", response_model=AutomationRunListResponse)
async def list_automation_runs(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    query: Annotated[AutomationRunQuery, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).list_runs(current_user, workspace_id, query)


@router.get("/pilot", response_model=AutomationPilotRead)
async def get_automation_pilot(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    return await AutomationOperationsService(db).get_latest_pilot(current_user, workspace_id)


@router.post("/pilot", response_model=AutomationPilotRead)
async def configure_automation_pilot(
    payload: AutomationPilotConfigureRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    await AutomationOperationsService(db)._authorize(current_user, workspace_id)
    await AutomationPilotLifecycleService(db).configure(
        actor_id=current_user.id,
        workspace_id=workspace_id,
        payload=payload,
    )
    return await AutomationOperationsService(db).get_latest_pilot(current_user, workspace_id)


@router.post("/pilot/validate", response_model=AutomationPilotValidationRead)
async def validate_automation_pilot(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotValidationRead:
    operations = AutomationOperationsService(db)
    await operations._authorize(current_user, workspace_id)
    pilot = await operations.repository.get_latest_pilot(workspace_id)
    if pilot is None:
        raise NotFoundError("Automation pilot not found")
    return await AutomationPilotLifecycleService(db).validate(pilot)


@router.post("/pilot/arm", response_model=AutomationPilotRead)
async def arm_automation_pilot(
    payload: AutomationPilotActionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    operations = AutomationOperationsService(db)
    await operations._authorize(current_user, workspace_id)
    pilot = await operations.repository.get_latest_pilot(workspace_id)
    if pilot is None:
        raise NotFoundError("Automation pilot not found")
    await AutomationPilotLifecycleService(db).arm(
        actor_id=current_user.id,
        pilot=pilot,
        reason=payload.reason,
        idempotency_key=payload.idempotency_key,
    )
    return await operations.get_latest_pilot(current_user, workspace_id)


@router.post("/pilot/cancel", response_model=AutomationPilotRead)
async def cancel_automation_pilot(
    payload: AutomationPilotActionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    operations = AutomationOperationsService(db)
    await operations._authorize(current_user, workspace_id)
    pilot = await operations.repository.get_latest_pilot(workspace_id)
    if pilot is None:
        raise NotFoundError("Automation pilot not found")
    await AutomationPilotLifecycleService(db).cancel(
        actor_id=current_user.id,
        pilot=pilot,
        reason=payload.reason,
        idempotency_key=payload.idempotency_key,
    )
    return await operations.get_latest_pilot(current_user, workspace_id)


@router.post("/pilot/emergency-stop", response_model=AutomationPilotRead)
async def emergency_stop_automation_pilot(
    payload: AutomationPilotActionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    operations = AutomationOperationsService(db)
    await operations._authorize(current_user, workspace_id)
    pilot = await operations.repository.get_latest_pilot(workspace_id)
    if pilot is None:
        raise NotFoundError("Automation pilot not found")
    await AutomationPilotLifecycleService(db).emergency_stop(
        actor_id=current_user.id,
        pilot=pilot,
        reason=payload.reason,
        idempotency_key=payload.idempotency_key,
    )
    return await operations.get_latest_pilot(current_user, workspace_id)


@router.post("/pilot/closeout", response_model=AutomationPilotRead)
async def closeout_automation_pilot(
    payload: AutomationPilotActionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPilotRead:
    operations = AutomationOperationsService(db)
    await operations._authorize(current_user, workspace_id)
    pilot = await operations.repository.get_latest_pilot(workspace_id)
    if pilot is None:
        raise NotFoundError("Automation pilot not found")
    await AutomationPilotLifecycleService(db).closeout(
        actor_id=current_user.id,
        pilot=pilot,
        reason=payload.reason,
        idempotency_key=payload.idempotency_key,
    )
    return await operations.get_latest_pilot(current_user, workspace_id)


@router.get("/runs/{run_id}", response_model=AutomationRunDetailResponse)
async def get_automation_run(
    run_id: UUID,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
    item_page: int = Query(1, ge=1),
    item_page_size: int = Query(25, ge=1, le=100),
):
    return await AutomationOperationsService(db).get_run(
        current_user,
        workspace_id,
        run_id,
        item_page=item_page,
        item_page_size=item_page_size,
    )


@router.get("/ai-reservations", response_model=AutomationReservationListResponse)
async def list_automation_reservations(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    query: Annotated[AutomationReservationQuery, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).list_reservations(
        current_user, workspace_id, query
    )


@router.get("/ai-reservations/{reservation_id}", response_model=AutomationReservationRead)
async def get_automation_reservation(
    reservation_id: UUID,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).get_reservation(
        current_user, workspace_id, reservation_id
    )


@router.post(
    "/ai-reservations/{reservation_id}/release",
    response_model=AutomationReservationRead,
)
async def release_automation_reservation(
    reservation_id: UUID,
    payload: AutomationReservationActionRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).release_reservation(
        current_user, workspace_id, reservation_id, payload
    )


@router.post(
    "/ai-reservations/{reservation_id}/review",
    response_model=AutomationReservationRead,
)
async def review_automation_reservation(
    reservation_id: UUID,
    payload: AutomationReservationReviewRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).review_reservation(
        current_user, workspace_id, reservation_id, payload
    )


@router.get("/audit-events", response_model=AutomationAuditEventListResponse)
async def list_automation_audit_events(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    query: Annotated[AutomationAuditEventQuery, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).list_audit_events(
        current_user, workspace_id, query
    )


@router.get("/ai-budget/summary", response_model=AutomationBudgetSummary)
async def get_automation_budget_summary(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await AutomationOperationsService(db).budget_summary(current_user, workspace_id)


@router.post(
    "/queue/prepare",
    response_model=AutomationQueuePrepareResponse,
)
async def prepare_automation_queue(
    payload: AutomationQueuePrepareRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationQueuePrepareResponse:
    return await AutomationQueueService(db).prepare(
        current_user,
        workspace_id,
        payload,
    )


@router.post(
    "/content/preview",
    response_model=AutomationContentPreviewResponse,
)
async def preview_automation_content(
    payload: AutomationContentPreviewRequest,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationContentPreviewResponse:
    return await AutomationContentGenerationService(db).preview(
        current_user,
        workspace_id,
        payload,
    )


@router.post(
    "/discovery/preview",
    response_model=AutomationDiscoveryPreviewResponse,
)
async def preview_automation_discovery(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationDiscoveryPreviewResponse:
    return await AutomationDiscoveryService(db).preview(current_user, workspace_id)


@router.get("/config", response_model=AutomationPolicyRead)
async def get_automation_config(
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPolicyRead:
    return await AutomationPolicyService(db).get(current_user, workspace_id)


@router.patch("/config", response_model=AutomationPolicyRead)
async def patch_automation_config(
    payload: AutomationPolicyPatch,
    current_user: CurrentUser,
    workspace_id: HttpWorkspaceId,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomationPolicyRead:
    return await AutomationPolicyService(db).patch(current_user, workspace_id, payload)
