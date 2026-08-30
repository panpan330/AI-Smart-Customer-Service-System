"""create daily_usage_counters

Revision ID: 6f35b071cfd2d5aff0baf29f
Revises: 9f4a7c2d1b6e
Create Date: 2026-08-30 07:03:56.826324

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '6f35b071cfd2d5aff0baf29f'
down_revision: str | Sequence[str] | None = '9f4a7c2d1b6e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the daily_usage_counters table."""
    op.create_table(
        "daily_usage_counters",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("question_count", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "usage_date"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_daily_usage_user", ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "question_count >= 0", name="ck_daily_usage_question_count_nonneg"
        ),
    )


def downgrade() -> None:
    """Drop the daily_usage_counters table."""
    op.drop_table("daily_usage_counters")
