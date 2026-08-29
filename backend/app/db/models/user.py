"""users table ORM model matching the frozen D0 database design."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserRole(StrEnum):
    USER = "USER"
    ADMIN = "ADMIN"


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


def utc_now() -> datetime:
    """Naive UTC datetime for MySQL DATETIME columns."""
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uk_users_email"),
        UniqueConstraint("phone", name="uk_users_phone"),
        CheckConstraint(
            "email IS NOT NULL OR phone IS NOT NULL",
            name="ck_users_identity_present",
        ),
        CheckConstraint("role IN ('USER', 'ADMIN')", name="ck_users_role_valid"),
        CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="ck_users_status_valid"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=UserRole.USER.value,
    )
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=UserStatus.ACTIVE.value,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
