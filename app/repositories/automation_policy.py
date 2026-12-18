from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_policy import AutomationPolicy
from app.models.workspace import Workspace
from app.repositories.base import BaseRepository


class AutomationPolicyRepository(BaseRepository[AutomationPolicy]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AutomationPolicy)

    async def get_by_workspace_id(
        self,
        workspace_id: UUID,
        *,
        for_update: bool = False,
    ) -> AutomationPolicy | None:
        statement = select(AutomationPolicy).where(
            AutomationPolicy.workspace_id == workspace_id
        )
        if for_update:
            statement = statement.with_for_update()
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def lock_workspace(self, workspace_id: UUID) -> Workspace | None:
        result = await self.session.execute(
            select(Workspace)
            .where(Workspace.id == workspace_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def list_enabled(self, *, limit: int = 100) -> list[tuple[UUID, UUID]]:
        """Return stable claim candidates without detached ORM state.

        The dispatcher re-reads and locks each policy before claiming it.  A
        scalar candidate scan avoids touching an expired ORM attribute between
        async database operations in long-lived worker tasks.
        """
        result = await self.session.execute(
            select(AutomationPolicy.id, AutomationPolicy.workspace_id)
            .where(AutomationPolicy.enabled.is_(True))
            .order_by(AutomationPolicy.workspace_id, AutomationPolicy.id)
            .limit(limit)
        )
        return [(policy_id, workspace_id) for policy_id, workspace_id in result.all()]

    async def get_active_for_claim(
        self,
        workspace_id: UUID,
        policy_id: UUID,
    ) -> AutomationPolicy | None:
        """Lock and validate the durable activation with the policy claim.

        The activation row and policy row are read in the same transaction as
        the daily-run insert.  Activation writers lock the policy before
        changing activation state, so a claim cannot pass a stale revision.
        External work is performed only after this short transaction commits.
        """
        policy = (
            await self.session.execute(
                select(AutomationPolicy)
                .where(
                    AutomationPolicy.id == policy_id,
                    AutomationPolicy.workspace_id == workspace_id,
                    AutomationPolicy.enabled.is_(True),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if policy is None:
            return None

        activation = (
            await self.session.execute(
                select(WorkspaceAutomationActivation)
                .where(
                    WorkspaceAutomationActivation.workspace_id == workspace_id,
                    WorkspaceAutomationActivation.active.is_(True),
                    WorkspaceAutomationActivation.policy_revision == policy.revision,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        return policy if activation is not None else None
