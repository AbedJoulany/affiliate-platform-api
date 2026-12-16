from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.automation_run import AutomationRun


class AutomationDiscoveryEvidence(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Sanitized, durable discovery evidence for one automation run."""

    __tablename__ = "automation_discovery_evidence"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_automation_discovery_evidence_run"),
    )

    run_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("automation_runs.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    api_method: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_sort: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_sort: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    page_size: Mapped[int] = mapped_column(Integer, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_status: Mapped[str | None] = mapped_column(String(128), nullable=True)
    raw_product_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    normalized_product_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    affiliate_eligible_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    policy_eligible_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selected_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rejection_counts: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict
    )
    terminal_outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    failure_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["AutomationRun"] = relationship(
        "AutomationRun", back_populates="discovery_evidence"
    )
