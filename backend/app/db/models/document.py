"""documents table ORM model with a stored generated active-hash column."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Column,
    Computed,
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


class DocumentStatus(StrEnum):
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"
    DELETING = "DELETING"
    DELETE_FAILED = "DELETE_FAILED"
    DELETED = "DELETED"


class DocumentFailureStage(StrEnum):
    PARSE = "PARSE"
    CHUNK = "CHUNK"
    EMBED = "EMBED"
    INDEX = "INDEX"
    DELETE = "DELETE"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_base_id",
            "active_content_hash",
            name="uk_documents_kb_active_hash",
        ),
        Index(
            "ix_documents_kb_status_created",
            "knowledge_base_id",
            "status",
            desc(Column("created_at", mysql.DATETIME(fsp=6))),
        ),
        Index("ix_documents_active_index_version", "active_index_version_id"),
        CheckConstraint(
            "status IN ('PROCESSING', 'READY', 'FAILED', 'DELETING', 'DELETE_FAILED', 'DELETED')",
            name="ck_documents_status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    knowledge_base_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "knowledge_bases.id", name="fk_documents_knowledge_base", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    uploaded_by: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", name="fk_documents_uploaded_by", ondelete="RESTRICT"),
        nullable=False,
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # 逻辑唯一生成列：DELETED 时输出 NULL（MySQL 唯一索引允许多个 NULL）
    active_content_hash: Mapped[str | None] = mapped_column(
        mysql.CHAR(64),
        Computed(
            "CASE WHEN status <> 'DELETED' THEN content_hash ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )
    active_index_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "index_versions.id",
            name="fk_documents_active_index_version",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=DocumentStatus.PROCESSING.value,
    )
    parser_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    chunk_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, default=0
    )
    failure_stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
