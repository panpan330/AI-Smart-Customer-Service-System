"""document_jobs table ORM model (MySQL-persisted worker queue)."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class DocumentJobOperation(StrEnum):
    INDEX = "INDEX"
    DELETE = "DELETE"
    OCR = "OCR"


class DocumentJobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    RETRY_WAIT = "RETRY_WAIT"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DocumentJob(Base):
    __tablename__ = "document_jobs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uk_document_jobs_idempotency_key"),
        Index(
            "ix_document_jobs_claim",
            "status",
            "available_at",
            "lease_expires_at",
        ),
        Index("ix_document_jobs_document", "document_id"),
        CheckConstraint(
            "operation IN ('INDEX', 'DELETE', 'OCR')",
            name="ck_document_jobs_operation_valid",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'RETRY_WAIT', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_document_jobs_status_valid",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_document_jobs_attempt_non_negative",
        ),
        CheckConstraint(
            "max_attempts > 0",
            name="ck_document_jobs_max_attempts_positive",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", name="fk_document_jobs_document", ondelete="CASCADE"),
        nullable=False,
    )
    target_index_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "index_versions.id",
            name="fk_document_jobs_target_index_version",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    operation: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=DocumentJobStatus.PENDING.value,
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, default=0
    )
    max_attempts: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False
    )
    available_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    lease_owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now, onupdate=utc_now
    )
