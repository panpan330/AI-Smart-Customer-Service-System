"""messages table ORM model matching the frozen D0 database design."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class MessageRole(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


class MessageStatus(StrEnum):
    PENDING = "PENDING"
    STREAMING = "STREAMING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class FinishReason(StrEnum):
    NORMAL = "NORMAL"
    FALLBACK = "FALLBACK"
    ERROR = "ERROR"
    CLIENT_DISCONNECTED = "CLIENT_DISCONNECTED"


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "sequence_no", name="uk_messages_session_sequence"
        ),
        CheckConstraint(
            "sequence_no > 0",
            name="ck_messages_sequence_positive",
        ),
        CheckConstraint("role IN ('USER', 'ASSISTANT')", name="ck_messages_role_valid"),
        CheckConstraint(
            "status IN ('PENDING', 'STREAMING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_messages_status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("chat_sessions.id", name="fk_messages_session", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence_no: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(mysql.MEDIUMTEXT, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
    )
    intent_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
