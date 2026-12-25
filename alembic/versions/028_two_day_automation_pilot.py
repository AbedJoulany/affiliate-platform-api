"""Add the durable two-day Product A pilot contract and slots."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "028"
down_revision: str | None = "027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "automation_pilots",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("policy_id", sa.UUID(), nullable=False),
        sa.Column("telegram_channel_id", sa.UUID(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="inactive"),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closeout_reason", sa.String(length=128), nullable=True),
        sa.Column("max_slots", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_daily_publications", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("max_total_publications", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_total_runs", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_discovery_requests", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_ai_attempts", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_products_per_slot", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("max_ai_tokens_per_attempt", sa.Integer(), nullable=False, server_default="6000"),
        sa.Column("max_daily_ai_tokens", sa.Integer(), nullable=False, server_default="18000"),
        sa.Column("max_total_ai_tokens", sa.Integer(), nullable=False, server_default="36000"),
        sa.Column("duplicate_window_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["policy_id"], ["automation_policies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["telegram_channel_id"], ["telegram_channels.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "start_date", "end_date", name="uq_automation_pilots_workspace_dates"
        ),
        sa.CheckConstraint("timezone = 'Asia/Jerusalem'", name="ck_automation_pilots_timezone"),
        sa.CheckConstraint(
            "status IN ('inactive', 'active', 'closing', 'closed', 'cancelled')",
            name="ck_automation_pilots_status",
        ),
        sa.CheckConstraint("max_slots = 6", name="ck_automation_pilots_max_slots"),
        sa.CheckConstraint(
            "max_daily_publications = 3", name="ck_automation_pilots_daily_publications"
        ),
        sa.CheckConstraint(
            "max_total_publications = 6", name="ck_automation_pilots_total_publications"
        ),
        sa.CheckConstraint(
            "max_total_ai_tokens = 36000", name="ck_automation_pilots_total_ai_tokens"
        ),
        sa.CheckConstraint(
            "max_daily_ai_tokens = 18000", name="ck_automation_pilots_daily_ai_tokens"
        ),
    )
    op.create_table(
        "automation_pilot_slots",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("pilot_id", sa.UUID(), nullable=False),
        sa.Column("slot_key", sa.String(length=32), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("local_time", sa.Time(), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="scheduled"),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closeout_reason", sa.String(length=128), nullable=True),
        sa.Column(
            "discovery_request_reserved", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("ai_attempt_reserved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ai_reserved_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "publication_attempt_reserved", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["pilot_id"], ["automation_pilots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pilot_id", "slot_key", name="uq_automation_pilot_slots_key"),
        sa.UniqueConstraint("pilot_id", "scheduled_for", name="uq_automation_pilot_slots_time"),
        sa.CheckConstraint(
            "status IN ('scheduled', 'claimed', 'running', 'completed', 'missed', "
            "'failed', 'uncertain', 'cancelled')",
            name="ck_automation_pilot_slots_status",
        ),
    )
    op.add_column("automation_runs", sa.Column("pilot_slot_id", sa.UUID(), nullable=True))
    op.add_column(
        "automation_runs",
        sa.Column("pilot_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_foreign_key(
        "fk_automation_runs_pilot_slot_id",
        "automation_runs",
        "automation_pilot_slots",
        ["pilot_slot_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "uq_automation_runs_workspace_policy_local_date", "automation_runs", type_="unique"
    )
    op.create_unique_constraint(
        "uq_automation_runs_workspace_policy_local_date",
        "automation_runs",
        ["workspace_id", "policy_id", "local_date", "pilot_slot_id"],
    )
    op.create_index(
        "uq_automation_runs_nonpilot_workspace_policy_local_date",
        "automation_runs",
        ["workspace_id", "policy_id", "local_date"],
        unique=True,
        postgresql_where=sa.text("pilot_slot_id IS NULL"),
        sqlite_where=sa.text("pilot_slot_id IS NULL"),
    )
    op.create_unique_constraint(
        "uq_automation_runs_pilot_slot", "automation_runs", ["pilot_slot_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_automation_runs_pilot_slot", "automation_runs", type_="unique")
    op.drop_index(
        "uq_automation_runs_nonpilot_workspace_policy_local_date", table_name="automation_runs"
    )
    op.drop_constraint(
        "uq_automation_runs_workspace_policy_local_date", "automation_runs", type_="unique"
    )
    op.create_unique_constraint(
        "uq_automation_runs_workspace_policy_local_date",
        "automation_runs",
        ["workspace_id", "policy_id", "local_date"],
    )
    op.drop_constraint("fk_automation_runs_pilot_slot_id", "automation_runs", type_="foreignkey")
    op.drop_column("automation_runs", "pilot_mode")
    op.drop_column("automation_runs", "pilot_slot_id")
    op.drop_table("automation_pilot_slots")
    op.drop_table("automation_pilots")
