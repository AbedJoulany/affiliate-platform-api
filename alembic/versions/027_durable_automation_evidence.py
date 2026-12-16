"""Persist sanitized automation evidence and affiliate continuity."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "027"
down_revision: str | None = "026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "automation_discovery_evidence",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("api_method", sa.String(length=128), nullable=False),
        sa.Column("policy_sort", sa.String(length=64), nullable=False),
        sa.Column("provider_sort", sa.String(length=64), nullable=True),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("page_size", sa.Integer(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("provider_status", sa.String(length=128), nullable=True),
        sa.Column("raw_product_count", sa.Integer(), nullable=True),
        sa.Column("normalized_product_count", sa.Integer(), nullable=True),
        sa.Column("affiliate_eligible_count", sa.Integer(), nullable=True),
        sa.Column("policy_eligible_count", sa.Integer(), nullable=True),
        sa.Column("selected_count", sa.Integer(), nullable=True),
        sa.Column(
            "rejection_counts",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("terminal_outcome", sa.String(length=64), nullable=False),
        sa.Column("failure_category", sa.String(length=100), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["run_id"], ["automation_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_automation_discovery_evidence_run"),
    )
    op.add_column(
        "automation_run_items", sa.Column("external_product_id", sa.String(128), nullable=True)
    )
    op.add_column(
        "automation_run_items", sa.Column("selection_policy", sa.String(128), nullable=True)
    )
    op.add_column("automation_run_items", sa.Column("selection_metrics", sa.JSON(), nullable=True))
    op.add_column(
        "automation_run_items",
        sa.Column("selected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "automation_run_items",
        sa.Column("affiliate_url_fingerprint", sa.String(64), nullable=True),
    )
    op.add_column(
        "automation_run_items",
        sa.Column("affiliate_url_continuity_status", sa.String(32), nullable=True),
    )
    op.add_column(
        "queue_items",
        sa.Column("automation_run_item_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "queue_items", sa.Column("affiliate_url_fingerprint", sa.String(64), nullable=True)
    )
    op.create_foreign_key(
        "fk_queue_items_automation_run_item_id",
        "queue_items",
        "automation_run_items",
        ["automation_run_item_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_queue_items_automation_run_item_id", "queue_items", ["automation_run_item_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_queue_items_automation_run_item_id", "queue_items", type_="unique")
    op.drop_constraint("fk_queue_items_automation_run_item_id", "queue_items", type_="foreignkey")
    op.drop_column("queue_items", "affiliate_url_fingerprint")
    op.drop_column("queue_items", "automation_run_item_id")
    op.drop_column("automation_run_items", "affiliate_url_continuity_status")
    op.drop_column("automation_run_items", "affiliate_url_fingerprint")
    op.drop_column("automation_run_items", "selected_at")
    op.drop_column("automation_run_items", "selection_metrics")
    op.drop_column("automation_run_items", "selection_policy")
    op.drop_column("automation_run_items", "external_product_id")
    op.drop_table("automation_discovery_evidence")
