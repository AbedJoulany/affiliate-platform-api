"""Add safe automation reservation review and operator audit records."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "023"
down_revision: str | None = "022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_automation_ai_usage_workspace_id",
        "automation_ai_usage_reservations",
        ["workspace_id", "id"],
    )
    op.create_table(
        "automation_ai_reservation_reviews",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("reservation_id", sa.UUID(), nullable=False),
        sa.Column("reviewed_by_id", sa.UUID(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "reservation_id"],
            [
                "automation_ai_usage_reservations.workspace_id",
                "automation_ai_usage_reservations.id",
            ],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reservation_id", name="uq_automation_ai_reservation_review"),
        sa.CheckConstraint(
            "review_note IS NULL OR length(review_note) <= 1000",
            name="ck_automation_ai_reservation_review_note_length",
        ),
    )
    op.create_index(
        "ix_automation_ai_reservation_reviews_workspace",
        "automation_ai_reservation_reviews",
        ["workspace_id"],
    )
    op.create_table(
        "automation_operator_audit_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("target_reservation_id", sa.UUID(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("before_status", sa.String(length=16), nullable=False),
        sa.Column("after_status", sa.String(length=16), nullable=False),
        sa.Column("logical_key", sa.String(length=220), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "target_reservation_id"],
            [
                "automation_ai_usage_reservations.workspace_id",
                "automation_ai_usage_reservations.id",
            ],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("logical_key", name="uq_automation_operator_audit_logical_key"),
        sa.CheckConstraint(
            "action IN ('reservation_release', 'reservation_review')",
            name="ck_automation_operator_audit_action",
        ),
        sa.CheckConstraint(
            "outcome = 'succeeded'", name="ck_automation_operator_audit_outcome"
        ),
    )
    op.create_index(
        "ix_automation_operator_audit_workspace_time",
        "automation_operator_audit_events",
        ["workspace_id", "occurred_at"],
    )
    op.create_index(
        "ix_automation_operator_audit_target",
        "automation_operator_audit_events",
        ["target_reservation_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_automation_operator_audit_target", table_name="automation_operator_audit_events"
    )
    op.drop_index(
        "ix_automation_operator_audit_workspace_time", table_name="automation_operator_audit_events"
    )
    op.drop_table("automation_operator_audit_events")
    op.drop_index(
        "ix_automation_ai_reservation_reviews_workspace",
        table_name="automation_ai_reservation_reviews",
    )
    op.drop_table("automation_ai_reservation_reviews")
    op.drop_constraint(
        "uq_automation_ai_usage_workspace_id",
        "automation_ai_usage_reservations",
        type_="unique",
    )
