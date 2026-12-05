"""Allow affiliate URLs longer than the historical 512-character limit."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "024"
down_revision: str | None = "023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_URL_COLUMNS = (
    ("products", "affiliate_url"),
    ("queue_items", "button_url"),
    ("automation_run_items", "affiliate_url_snapshot"),
)


def _assert_no_overlong_values() -> None:
    bind = op.get_bind()
    for table_name, column_name in _URL_COLUMNS:
        column = sa.column(column_name)
        table = sa.table(table_name, column)
        count = bind.execute(
            sa.select(sa.func.count()).select_from(table).where(sa.func.length(column) > 512)
        ).scalar_one()
        if count:
            raise RuntimeError(
                f"Cannot downgrade {table_name}.{column_name}: "
                f"{count} value(s) exceed 512 characters"
            )


def upgrade() -> None:
    for table_name, column_name in _URL_COLUMNS:
        op.alter_column(
            table_name,
            column_name,
            existing_type=sa.String(length=512),
            type_=sa.Text(),
            existing_nullable=True,
        )


def downgrade() -> None:
    # Refuse before changing any column so downgrade cannot silently truncate
    # an affiliate URL or leave a partially downgraded schema.
    _assert_no_overlong_values()
    for table_name, column_name in _URL_COLUMNS:
        op.alter_column(
            table_name,
            column_name,
            existing_type=sa.Text(),
            type_=sa.String(length=512),
            existing_nullable=True,
        )
