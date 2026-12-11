from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin


class WorkspaceAutomationActivation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Durable operator approval, distinct from effective execution availability."""

    __tablename__ = "workspace_automation_activations"
    __table_args__ = (UniqueConstraint("workspace_id", name="uq_workspace_automation_activation"),)

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    policy_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    changed_by_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class AutomationControlAudit(Base, UUIDPrimaryKeyMixin):
    """Append-only audit for activation and provider-attempt control actions."""

    __tablename__ = "automation_control_audits"
    __table_args__ = (UniqueConstraint("logical_key", name="uq_automation_control_audit_logical"),)

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, default="succeeded")
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    before_state: Mapped[str] = mapped_column(String(32), nullable=False)
    after_state: Mapped[str] = mapped_column(String(32), nullable=False)
    logical_key: Mapped[str] = mapped_column(String(220), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
