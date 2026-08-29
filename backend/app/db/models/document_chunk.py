"""document_chunks table ORM model (v0.5: persisted parsed chunks).

Chunk `id` doubles as the Qdrant Point ID and is derived deterministically
(UUIDv5), so retries never duplicate points or rows.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "index_version_id",
            "chunk_index",
            name="uk_document_chunks_doc_version_index",
        ),
        Index(
            "ix_document_chunks_version_document",
            "index_version_id",
            "document_id",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_index_non_negative",
        ),
        CheckConstraint(
            "char_count > 0",
            name="ck_document_chunks_char_count_positive",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", name="fk_document_chunks_document", ondelete="RESTRICT"),
        nullable=False,
    )
    index_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "index_versions.id",
            name="fk_document_chunks_index_version",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False
    )
    heading: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_start: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    page_end: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    content: Mapped[str] = mapped_column(mysql.MEDIUMTEXT, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    char_count: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False
    )
    token_count: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(mysql.JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
