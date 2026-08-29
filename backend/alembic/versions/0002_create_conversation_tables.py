"""create chat_sessions, messages and message_feedback tables

Revision ID: 5bacd344b4eb
Revises: 86c11c058c26
Create Date: 2026-09-01 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '5bacd344b4eb'
down_revision: str | Sequence[str] | None = '86c11c058c26'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create chat_sessions, then messages, then message_feedback."""
    op.create_table(
        "chat_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("last_message_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_chat_sessions_user",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="ck_chat_sessions_status_valid",
        ),
    )
    op.create_index(
        "ix_chat_sessions_user_last_message",
        "chat_sessions",
        ["user_id", sa.text("last_message_at DESC")],
    )
    op.create_index(
        "ix_chat_sessions_user_status_updated",
        "chat_sessions",
        ["user_id", "status", sa.text("updated_at DESC")],
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("sequence_no", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column(
            "role",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("content", mysql.MEDIUMTEXT, nullable=False),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("intent_code", sa.String(length=40), nullable=True),
        sa.Column("finish_reason", sa.String(length=40), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["chat_sessions.id"],
            name="fk_messages_session",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "session_id", "sequence_no", name="uk_messages_session_sequence"
        ),
        sa.CheckConstraint("sequence_no > 0", name="ck_messages_sequence_positive"),
        sa.CheckConstraint(
            "role IN ('USER', 'ASSISTANT')", name="ck_messages_role_valid"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'STREAMING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_messages_status_valid",
        ),
    )

    op.create_table(
        "message_feedback",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("assistant_message_id", sa.String(length=36), nullable=False),
        sa.Column("rating", mysql.TINYINT, nullable=False),
        sa.Column("comment", sa.String(length=1000), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_message_feedback_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["messages.id"],
            name="fk_message_feedback_message",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "user_id",
            "assistant_message_id",
            name="uk_message_feedback_user_message",
        ),
        sa.CheckConstraint(
            "rating IN (1, -1)",
            name="ck_message_feedback_rating_valid",
        ),
    )
    op.create_index(
        "ix_message_feedback_assistant_message",
        "message_feedback",
        ["assistant_message_id"],
    )


def downgrade() -> None:
    """Drop message_feedback, then messages, then chat_sessions."""
    op.drop_index("ix_message_feedback_assistant_message", table_name="message_feedback")
    op.drop_table("message_feedback")
    op.drop_table("messages")
    op.drop_index("ix_chat_sessions_user_status_updated", table_name="chat_sessions")
    op.drop_index("ix_chat_sessions_user_last_message", table_name="chat_sessions")
    op.drop_table("chat_sessions")
