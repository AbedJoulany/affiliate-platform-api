"""Raise the durable pilot ceilings for the approved 12-hour contract.

Migration 028 is historical and is intentionally left unchanged.  The wider
checks retain compatibility with any inactive two-day ledger rows while the
application service creates only the new single-day, eight-slot contract.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "029"
down_revision: str | None = "028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in (
        "ck_automation_pilots_max_slots",
        "ck_automation_pilots_daily_publications",
        "ck_automation_pilots_total_publications",
        "ck_automation_pilots_daily_ai_tokens",
        "ck_automation_pilots_total_ai_tokens",
    ):
        op.drop_constraint(name, "automation_pilots", type_="check")

    op.create_check_constraint(
        "ck_automation_pilots_max_slots",
        "automation_pilots",
        "max_slots BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_daily_publications",
        "automation_pilots",
        "max_daily_publications BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_total_publications",
        "automation_pilots",
        "max_total_publications BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_total_runs",
        "automation_pilots",
        "max_total_runs BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_discovery_requests",
        "automation_pilots",
        "max_discovery_requests BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_ai_attempts",
        "automation_pilots",
        "max_ai_attempts BETWEEN 1 AND 8",
    )
    op.create_check_constraint(
        "ck_automation_pilots_daily_ai_tokens",
        "automation_pilots",
        "max_daily_ai_tokens BETWEEN 1 AND 48000",
    )
    op.create_check_constraint(
        "ck_automation_pilots_total_ai_tokens",
        "automation_pilots",
        "max_total_ai_tokens BETWEEN 1 AND 48000",
    )

    for column, default in (
        ("max_slots", "8"),
        ("max_daily_publications", "8"),
        ("max_total_publications", "8"),
        ("max_total_runs", "8"),
        ("max_discovery_requests", "8"),
        ("max_ai_attempts", "8"),
        ("max_products_per_slot", "1"),
        ("max_daily_ai_tokens", "48000"),
        ("max_total_ai_tokens", "48000"),
    ):
        op.alter_column(
            "automation_pilots",
            column,
            existing_type=sa.Integer(),
            server_default=default,
        )


def downgrade() -> None:
    for name in (
        "ck_automation_pilots_max_slots",
        "ck_automation_pilots_daily_publications",
        "ck_automation_pilots_total_publications",
        "ck_automation_pilots_total_runs",
        "ck_automation_pilots_discovery_requests",
        "ck_automation_pilots_ai_attempts",
        "ck_automation_pilots_daily_ai_tokens",
        "ck_automation_pilots_total_ai_tokens",
    ):
        op.drop_constraint(name, "automation_pilots", type_="check")

    has_intensive_rows = bool(
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM automation_pilots "
                "WHERE max_slots > 6 OR max_daily_publications > 3 "
                "OR max_total_publications > 6 OR max_daily_ai_tokens > 18000 "
                "OR max_total_ai_tokens > 36000)"
            )
        )
        .scalar()
    )
    if has_intensive_rows:
        # Do not invalidate or rewrite newer pilot records during a rollback.
        # Migration 028 will remove these tables on a full downgrade to 027.
        op.create_check_constraint(
            "ck_automation_pilots_max_slots",
            "automation_pilots",
            "max_slots BETWEEN 1 AND 8",
        )
        op.create_check_constraint(
            "ck_automation_pilots_daily_publications",
            "automation_pilots",
            "max_daily_publications BETWEEN 1 AND 8",
        )
        op.create_check_constraint(
            "ck_automation_pilots_total_publications",
            "automation_pilots",
            "max_total_publications BETWEEN 1 AND 8",
        )
        op.create_check_constraint(
            "ck_automation_pilots_daily_ai_tokens",
            "automation_pilots",
            "max_daily_ai_tokens BETWEEN 1 AND 48000",
        )
        op.create_check_constraint(
            "ck_automation_pilots_total_ai_tokens",
            "automation_pilots",
            "max_total_ai_tokens BETWEEN 1 AND 48000",
        )
    else:
        op.create_check_constraint(
            "ck_automation_pilots_max_slots",
            "automation_pilots",
            "max_slots = 6",
        )
        op.create_check_constraint(
            "ck_automation_pilots_daily_publications",
            "automation_pilots",
            "max_daily_publications = 3",
        )
        op.create_check_constraint(
            "ck_automation_pilots_total_publications",
            "automation_pilots",
            "max_total_publications = 6",
        )
        op.create_check_constraint(
            "ck_automation_pilots_daily_ai_tokens",
            "automation_pilots",
            "max_daily_ai_tokens = 18000",
        )
        op.create_check_constraint(
            "ck_automation_pilots_total_ai_tokens",
            "automation_pilots",
            "max_total_ai_tokens = 36000",
        )

    for column, default in (
        ("max_slots", "6"),
        ("max_daily_publications", "3"),
        ("max_total_publications", "6"),
        ("max_total_runs", "6"),
        ("max_discovery_requests", "6"),
        ("max_ai_attempts", "6"),
        ("max_products_per_slot", "20"),
        ("max_daily_ai_tokens", "18000"),
        ("max_total_ai_tokens", "36000"),
    ):
        op.alter_column(
            "automation_pilots",
            column,
            existing_type=sa.Integer(),
            server_default=default,
        )

