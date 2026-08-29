"""knowledge_bases table ORM model."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    desc,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class KnowledgeBaseStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        UniqueConstraint("name", name="uk_knowledge_bases_name"),
        Index(
            "ix_knowledge_bases_status_created",
            "status",
            desc(Column("created_at", mysql.DATETIME(fsp=6))),
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="ck_knowledge_bases_status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(mysql.TEXT, nullable=False)
    routing_keywords: Mapped[list[str]] = mapped_column(mysql.JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=KnowledgeBaseStatus.ACTIVE.value,
    )
    created_by: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "users.id", name="fk_knowledge_bases_created_by", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
