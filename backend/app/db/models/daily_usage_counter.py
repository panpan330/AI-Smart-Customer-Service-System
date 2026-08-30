"""daily_usage_counters table ORM model (v0.8 daily question quota)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class DailyUsageCounter(Base):
    __tablename__ = "daily_usage_counters"
    __table_args__ = (
        CheckConstraint(
            "question_count >= 0", name="ck_daily_usage_question_count_nonneg"
        ),
    )

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", name="fk_daily_usage_user", ondelete="RESTRICT"),
        primary_key=True,
    )
    usage_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    question_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, default=0
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
