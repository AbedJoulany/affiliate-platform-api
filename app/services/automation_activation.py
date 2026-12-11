from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.config import get_settings
from app.core.enums import UserRole, WorkspaceMembershipRole
from app.models.automation_activation import AutomationControlAudit, WorkspaceAutomationActivation
from app.models.automation_policy import AutomationPolicy
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.queue_attempt_resolution import QueuePublishAttemptResolution
from app.repositories.workspace import WorkspaceMembershipRepository
from app.services.automation_ai_budget import AutomationAIBudgetError, AutomationAIBudgetService
from app.services.automation_execution_gate import (
    automation_execution_available,
    automation_execution_permitted,
)
from app.services.automation_policy import AutomationPolicyService
from app.services.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError


class AutomationActivationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.memberships = WorkspaceMembershipRepository(session)

    async def _authorize(self, user: User, workspace_id: UUID) -> None:
        if user.role == UserRole.ADMIN:
            return
        membership = await self.memberships.get_membership(workspace_id, user.id)
        if membership is None or membership.role != WorkspaceMembershipRole.OWNER:
            raise ForbiddenError()

    async def get_state(self, user: User, workspace_id: UUID):
        await self._authorize(user, workspace_id)
        activation = await self.session.scalar(
            select(WorkspaceAutomationActivation).where(
                WorkspaceAutomationActivation.workspace_id == workspace_id
            )
        )
        effective = bool(
            activation
            and activation.active
            and await automation_execution_permitted(automation_execution_available())
        )
        return activation, effective

    async def enable(self, user: User, workspace_id: UUID, payload) -> tuple[object, bool]:
        await self._authorize(user, workspace_id)
        if payload.idempotency_key:
            existing_audit = await self.session.scalar(
                select(AutomationControlAudit).where(
                    AutomationControlAudit.workspace_id == workspace_id,
                    AutomationControlAudit.action == "activation_enable",
                    AutomationControlAudit.idempotency_key == payload.idempotency_key,
                )
            )
            if existing_audit is not None:
                if existing_audit.reason != payload.reason.strip():
                    raise ConflictError("activation_idempotency_conflict")
                activation = await self.session.scalar(
                    select(WorkspaceAutomationActivation).where(
                        WorkspaceAutomationActivation.workspace_id == workspace_id
                    )
                )
                return activation, False
        policy = await self.session.scalar(
            select(AutomationPolicy)
            .where(AutomationPolicy.workspace_id == workspace_id)
            .with_for_update()
        )
        if policy is None:
            raise ValidationError("Save an automation policy before activation")
        if policy.revision != payload.expected_policy_revision:
            raise ConflictError("Automation policy changed; reload before activation")
        if not policy.enabled:
            raise ValidationError("Enable the saved automation policy before activation")
        evaluation = await AutomationPolicyService(self.session)._evaluate_destination(
            policy, workspace_id, for_update=True
        )
        if not evaluation.ready:
            raise ValidationError(evaluation.warning or "Automation destination is not ready")
        settings = get_settings()
        provider = policy.ai_provider or settings.ai_default_provider.value
        model = settings.gemini_model if provider == "gemini" else settings.openai_model
        try:
            AutomationAIBudgetService(self.session).plan(provider, model)
        except AutomationAIBudgetError as exc:
            raise ValidationError(f"AI budget is not ready: {exc.category}") from exc

        activation = await self.session.scalar(
            select(WorkspaceAutomationActivation)
            .where(WorkspaceAutomationActivation.workspace_id == workspace_id)
            .with_for_update()
        )
        now = datetime.now(UTC)
        before = "active" if activation and activation.active else "inactive"
        if activation is None:
            activation = WorkspaceAutomationActivation(
                workspace_id=workspace_id,
                policy_revision=policy.revision,
                active=True,
                changed_by_id=user.id,
                changed_at=now,
                reason=payload.reason.strip(),
            )
            self.session.add(activation)
        else:
            activation.policy_revision = policy.revision
            activation.active = True
            activation.changed_by_id = user.id
            activation.changed_at = now
            activation.reason = payload.reason.strip()
        await self._audit(
            workspace_id, user.id, "activation_enable", activation.id,
            before, "active", payload.reason, payload.idempotency_key,
        )
        await self.session.commit()
        return activation, False

    async def disable(self, user: User, workspace_id: UUID, payload) -> tuple[object | None, bool]:
        await self._authorize(user, workspace_id)
        if payload.idempotency_key:
            existing_audit = await self.session.scalar(
                select(AutomationControlAudit).where(
                    AutomationControlAudit.workspace_id == workspace_id,
                    AutomationControlAudit.action == "activation_disable",
                    AutomationControlAudit.idempotency_key == payload.idempotency_key,
                )
            )
            if existing_audit is not None:
                if existing_audit.reason != payload.reason.strip():
                    raise ConflictError("activation_idempotency_conflict")
                activation = await self.session.scalar(
                    select(WorkspaceAutomationActivation).where(
                        WorkspaceAutomationActivation.workspace_id == workspace_id
                    )
                )
                return activation, False
        activation = await self.session.scalar(
            select(WorkspaceAutomationActivation)
            .where(WorkspaceAutomationActivation.workspace_id == workspace_id)
            .with_for_update()
        )
        if activation is None:
            return None, False
        before = "active" if activation.active else "inactive"
        now = datetime.now(UTC)
        activation.active = False
        activation.changed_by_id = user.id
        activation.changed_at = now
        activation.reason = payload.reason.strip()
        await self._audit(
            workspace_id, user.id, "activation_disable", activation.id,
            before, "inactive", payload.reason, payload.idempotency_key,
        )
        await self.session.commit()
        return activation, False

    async def _audit(
        self, workspace_id: UUID, actor_id: UUID, action: str, target_id: UUID,
        before: str, after: str, reason: str, idempotency_key: str | None,
    ) -> None:
        logical_key = f"{action}:{target_id}:{idempotency_key or uuid4()}"
        self.session.add(
            AutomationControlAudit(
                workspace_id=workspace_id,
                actor_id=actor_id,
                action=action,
                target_id=target_id,
                occurred_at=datetime.now(UTC),
                outcome="succeeded",
                reason=reason.strip(),
                before_state=before,
                after_state=after,
                logical_key=logical_key,
                idempotency_key=idempotency_key,
            )
        )

    async def resolve_telegram_attempt(
        self, user: User, workspace_id: UUID, attempt_id: UUID, payload
    ):
        await self._authorize(user, workspace_id)
        attempt = await self.session.scalar(
            select(QueuePublishAttempt)
            .join(QueuePublishAttempt.queue_item)
            .where(
                QueuePublishAttempt.id == attempt_id,
                QueuePublishAttempt.provider == "telegram",
                QueuePublishAttempt.queue_item.has(workspace_id=workspace_id),
            )
            .with_for_update()
        )
        if attempt is None:
            raise NotFoundError("Telegram publishing attempt not found")
        if attempt.status != "started":
            raise ConflictError("Only unresolved Telegram attempts can be resolved")
        existing = await self.session.scalar(
            select(QueuePublishAttemptResolution).where(
                QueuePublishAttemptResolution.attempt_id == attempt_id
            )
        )
        if existing is not None:
            if existing.outcome != payload.outcome or existing.reason != payload.reason.strip():
                raise ConflictError("resolution_idempotency_conflict")
            return existing
        resolution = QueuePublishAttemptResolution(
            workspace_id=workspace_id,
            attempt_id=attempt_id,
            actor_id=user.id,
            outcome=payload.outcome,
            reason=payload.reason.strip(),
            logical_key=f"telegram-resolution:{attempt_id}",
            idempotency_key=payload.idempotency_key,
            resolved_at=datetime.now(UTC),
            evidence_note=payload.evidence_note,
        )
        self.session.add(resolution)
        await self._audit(
            workspace_id, user.id, "telegram_attempt_resolution", attempt_id,
            "started", payload.outcome, payload.reason, payload.idempotency_key,
        )
        await self.session.commit()
        return resolution

    async def list_telegram_attempts(self, user: User, workspace_id: UUID):
        await self._authorize(user, workspace_id)
        resolved = select(QueuePublishAttemptResolution.attempt_id).where(
            QueuePublishAttemptResolution.attempt_id == QueuePublishAttempt.id
        )
        result = await self.session.execute(
            select(QueuePublishAttempt)
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .where(
                QueueItem.workspace_id == workspace_id,
                QueuePublishAttempt.provider == "telegram",
                QueuePublishAttempt.status == "started",
                ~resolved.exists(),
            )
            .order_by(QueuePublishAttempt.occurred_at.asc(), QueuePublishAttempt.id.asc())
            .limit(25)
        )
        return list(result.scalars().all())
