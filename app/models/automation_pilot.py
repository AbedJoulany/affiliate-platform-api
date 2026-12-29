from datetime import date, datetime, time
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.automation_policy import AutomationPolicy
    from app.models.channel import TelegramChannel
    from app.models.workspace import Workspace


class AutomationPilot(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Durable, inactive-by-default contract for one bounded Product A pilot."""

    __tablename__ = "automation_pilots"
    __table_args__ = (
        CheckConstraint("timezone = 'Asia/Jerusalem'", name="ck_automation_pilots_timezone"),
        CheckConstraint(
            "status IN ('inactive', 'active', 'closing', 'closed', 'cancelled')",
            name="ck_automation_pilots_status",
        ),
        CheckConstraint(
            "lifecycle_state IN ("
            "'configured', 'armed', 'running', 'stopping', 'closed', 'failed', 'operator_review'"
            ")",
            name="ck_automation_pilots_lifecycle_state",
        ),
        CheckConstraint(
            "eligibility_mode IN ('verified_free_tier', 'owner_cost_acceptance')",
            name="ck_automation_pilots_eligibility_mode",
        ),
        CheckConstraint("max_slots BETWEEN 1 AND 8", name="ck_automation_pilots_max_slots"),
        CheckConstraint(
            "max_daily_publications BETWEEN 1 AND 8",
            name="ck_automation_pilots_daily_publications",
        ),
        CheckConstraint(
            "max_total_publications BETWEEN 1 AND 8",
            name="ck_automation_pilots_total_publications",
        ),
        CheckConstraint(
            "max_total_runs BETWEEN 1 AND 8", name="ck_automation_pilots_total_runs"
        ),
        CheckConstraint(
            "max_discovery_requests BETWEEN 1 AND 8",
            name="ck_automation_pilots_discovery_requests",
        ),
        CheckConstraint(
            "max_ai_attempts BETWEEN 1 AND 8", name="ck_automation_pilots_ai_attempts"
        ),
        CheckConstraint(
            "max_daily_ai_tokens BETWEEN 1 AND 48000",
            name="ck_automation_pilots_daily_ai_tokens",
        ),
        CheckConstraint(
            "max_total_ai_tokens BETWEEN 1 AND 48000",
            name="ck_automation_pilots_total_ai_tokens",
        ),
        UniqueConstraint(
            "workspace_id", "start_date", "end_date", name="uq_automation_pilots_workspace_dates"
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    policy_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("automation_policies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    telegram_channel_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("telegram_channels.id", ondelete="RESTRICT"),
        nullable=False,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Jerusalem")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="inactive")
    lifecycle_state: Mapped[str] = mapped_column(
        String(24), nullable=False, default="configured", server_default="configured"
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closeout_reason: Mapped[str | None] = mapped_column(String(128))

    eligibility_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="verified_free_tier",
        server_default="verified_free_tier",
    )
    cost_authorized_by_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    cost_authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cost_authorized_limits: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    cost_authorization_note: Mapped[str | None] = mapped_column(String(1000))
    cost_authorization_hash: Mapped[str | None] = mapped_column(String(64))

    max_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_daily_publications: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_total_publications: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_total_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_discovery_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_ai_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_products_per_slot: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_ai_tokens_per_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=6000)
    max_daily_ai_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=48000)
    max_total_ai_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=48000)
    duplicate_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)

    workspace: Mapped["Workspace"] = relationship("Workspace")
    policy: Mapped["AutomationPolicy"] = relationship("AutomationPolicy")
    channel: Mapped["TelegramChannel"] = relationship("TelegramChannel")
    slots: Mapped[list["AutomationPilotSlot"]] = relationship(
        "AutomationPilotSlot", back_populates="pilot", cascade="all, delete-orphan"
    )


class AutomationPilotSlot(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One of the eight pre-materialized local-time pilot slots."""

    __tablename__ = "automation_pilot_slots"
    __table_args__ = (
        UniqueConstraint("pilot_id", "slot_key", name="uq_automation_pilot_slots_key"),
        UniqueConstraint("pilot_id", "scheduled_for", name="uq_automation_pilot_slots_time"),
        CheckConstraint(
            "status IN ('scheduled', 'claimed', 'running', 'completed', 'missed', "
            "'failed', 'uncertain', 'cancelled')",
            name="ck_automation_pilot_slots_status",
        ),
    )

    pilot_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("automation_pilots.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slot_key: Mapped[str] = mapped_column(String(32), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    local_time: Mapped[time] = mapped_column(Time, nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closeout_reason: Mapped[str | None] = mapped_column(String(128))
    discovery_request_reserved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_attempt_reserved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_reserved_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    publication_attempt_reserved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    pilot: Mapped["AutomationPilot"] = relationship(back_populates="slots")
