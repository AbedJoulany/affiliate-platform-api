"""Add durable bounded-cycle execution state."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "026"
down_revision: str | None = "025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "automation_runs",
        sa.Column("bounded_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "automation_runs",
        sa.Column("discovery_request_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_automation_runs_discovery_request_count_nonnegative",
        "automation_runs",
        "discovery_request_count >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_automation_runs_discovery_request_count_nonnegative",
        "automation_runs",
        type_="check",
    )
    op.drop_column("automation_runs", "discovery_request_count")
    op.drop_column("automation_runs", "bounded_mode")
