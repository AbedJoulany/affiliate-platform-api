"""Add auditable pilot lifecycle and bounded cost authorization fields.

The migration is additive and defaults every existing pilot to the inactive,
configured state.  It does not arm or activate an existing record.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "030"
down_revision: str | None = "029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "automation_pilots",
        sa.Column(
            "lifecycle_state",
            sa.String(length=24),
            nullable=False,
            server_default="configured",
        ),
    )
    op.add_column(
        "automation_pilots",
        sa.Column(
            "eligibility_mode",
            sa.String(length=32),
            nullable=False,
            server_default="verified_free_tier",
        ),
    )
    op.add_column(
        "automation_pilots",
        sa.Column("cost_authorized_by_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "automation_pilots",
        sa.Column("cost_authorized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "automation_pilots",
        sa.Column("cost_authorized_limits", sa.JSON(), nullable=True),
    )
    op.add_column(
        "automation_pilots",
        sa.Column("cost_authorization_note", sa.String(length=1000), nullable=True),
    )
    op.add_column(
        "automation_pilots",
        sa.Column("cost_authorization_hash", sa.String(length=64), nullable=True),
    )
    op.create_foreign_key(
        "fk_automation_pilots_cost_authorized_by",
        "automation_pilots",
        "users",
        ["cost_authorized_by_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_automation_pilots_lifecycle_state",
        "automation_pilots",
        "lifecycle_state IN ("
        "'configured', 'armed', 'running', 'stopping', 'closed', 'failed', 'operator_review'"
        ")",
    )
    op.create_check_constraint(
        "ck_automation_pilots_eligibility_mode",
        "automation_pilots",
        "eligibility_mode IN ('verified_free_tier', 'owner_cost_acceptance')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_automation_pilots_eligibility_mode", "automation_pilots", type_="check")
    op.drop_constraint("ck_automation_pilots_lifecycle_state", "automation_pilots", type_="check")
    op.drop_constraint(
        "fk_automation_pilots_cost_authorized_by", "automation_pilots", type_="foreignkey"
    )
    for column in (
        "cost_authorization_hash",
        "cost_authorization_note",
        "cost_authorized_limits",
        "cost_authorized_at",
        "cost_authorized_by_id",
        "eligibility_mode",
        "lifecycle_state",
    ):
        op.drop_column("automation_pilots", column)
