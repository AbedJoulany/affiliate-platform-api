from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AutomationAIReservationReview(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "automation_ai_reservation_reviews"
    __table_args__ = (
        UniqueConstraint("reservation_id", name="uq_automation_ai_reservation_review"),
        ForeignKeyConstraint(
            ["workspace_id", "reservation_id"],
            [
                "automation_ai_usage_reservations.workspace_id",
                "automation_ai_usage_reservations.id",
            ],
            ondelete="RESTRICT",
        ),
        Index("ix_automation_ai_reservation_reviews_workspace", "workspace_id"),
        CheckConstraint(
            "review_note IS NULL OR length(review_note) <= 1000",
            name="ck_automation_ai_reservation_review_note_length",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    reservation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=False,
    )
    reviewed_by_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    reservation = relationship("AutomationAIUsageReservation", back_populates="review")
    reviewer = relationship("User")


class AutomationOperatorAuditEvent(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "automation_operator_audit_events"
    __table_args__ = (
        UniqueConstraint("logical_key", name="uq_automation_operator_audit_logical_key"),
        ForeignKeyConstraint(
            ["workspace_id", "target_reservation_id"],
            [
                "automation_ai_usage_reservations.workspace_id",
                "automation_ai_usage_reservations.id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "action IN ('reservation_release', 'reservation_review')",
            name="ck_automation_operator_audit_action",
        ),
        CheckConstraint("outcome = 'succeeded'", name="ck_automation_operator_audit_outcome"),
        Index("ix_automation_operator_audit_workspace_time", "workspace_id", "occurred_at"),
        Index("ix_automation_operator_audit_target", "target_reservation_id", "occurred_at"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    target_reservation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=False,
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    before_status: Mapped[str] = mapped_column(String(16), nullable=False)
    after_status: Mapped[str] = mapped_column(String(16), nullable=False)
    logical_key: Mapped[str] = mapped_column(String(220), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
