"""create message_suggestions table

Revision ID: b3d5f4902c11
Revises: a2c4e8b6d0f1
Create Date: 2026-05-12 09:00:00.000000

Add the ``message_suggestions`` table matching the frozen D0 database design
for v1.1 follow-up suggestions: one row per clickable follow-up question,
ordered by ``position`` (1-3) under its assistant message.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "b3d5f4902c11"
down_revision: str | Sequence[str] | None = "a2c4e8b6d0f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the message_suggestions table."""
    op.create_table(
        "message_suggestions",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column("assistant_message_id", mysql.CHAR(36), nullable=False),
        sa.Column("position", mysql.TINYINT(unsigned=True), nullable=False),
        sa.Column("content", sa.String(length=500), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["messages.id"],
            name="fk_message_suggestions_message",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "assistant_message_id",
            "position",
            name="uk_message_suggestions_message_position",
        ),
        sa.CheckConstraint(
            "position BETWEEN 1 AND 3",
            name="ck_message_suggestions_position_range",
        ),
    )


def downgrade() -> None:
    """Drop the message_suggestions table."""
    op.drop_table("message_suggestions")
