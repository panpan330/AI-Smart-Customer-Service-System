"""create users table

Revision ID: 86c11c058c26
Revises:
Create Date: 2026-08-29 09:08:28.224737

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '86c11c058c26'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the users table with named unique/check constraints."""
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "role",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("last_login_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uk_users_email"),
        sa.UniqueConstraint("phone", name="uk_users_phone"),
        sa.CheckConstraint(
            "email IS NOT NULL OR phone IS NOT NULL",
            name="ck_users_identity_present",
        ),
        sa.CheckConstraint("role IN ('USER', 'ADMIN')", name="ck_users_role_valid"),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'DISABLED')", name="ck_users_status_valid"
        ),
    )


def downgrade() -> None:
    """Drop the users table."""
    op.drop_table("users")
