"""message_suggestions table ORM model (v1.1 clickable follow-up suggestions)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class MessageSuggestion(Base):
    __tablename__ = "message_suggestions"
    __table_args__ = (
        UniqueConstraint(
            "assistant_message_id",
            "position",
            name="uk_message_suggestions_message_position",
        ),
        CheckConstraint(
            "position BETWEEN 1 AND 3",
            name="ck_message_suggestions_position_range",
        ),
    )

    id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
    )
    assistant_message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "messages.id", name="fk_message_suggestions_message", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(
        mysql.TINYINT(unsigned=True), nullable=False
    )
    content: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
