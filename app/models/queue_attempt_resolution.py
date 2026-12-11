from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin


class QueuePublishAttemptResolution(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Operator evidence for an ambiguous attempt; it never retries or unblocks it."""

    __tablename__ = "queue_publish_attempt_resolutions"
    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_queue_publish_attempt_resolution"),
        UniqueConstraint("logical_key", name="uq_queue_publish_attempt_resolution_logical"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("queue_publish_attempts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    actor_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    logical_key: Mapped[str] = mapped_column(String(220), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
