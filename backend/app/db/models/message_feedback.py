"""message_feedback table ORM model matching the frozen D0 database design."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class FeedbackRating(StrEnum):
    LIKE = "like"
    DISLIKE = "dislike"


class MessageFeedback(Base):
    __tablename__ = "message_feedback"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "assistant_message_id",
            name="uk_message_feedback_user_message",
        ),
        Index(
            "ix_message_feedback_assistant_message",
            "assistant_message_id",
        ),
        CheckConstraint(
            "rating IN (1, -1)",
            name="ck_message_feedback_rating_valid",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", name="fk_message_feedback_user", ondelete="RESTRICT"),
        nullable=False,
    )
    assistant_message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", name="fk_message_feedback_message", ondelete="CASCADE"),
        nullable=False,
    )
    rating: Mapped[int] = mapped_column(mysql.TINYINT, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
