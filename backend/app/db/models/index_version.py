"""index_versions table ORM model (D0 frozen fields; v0.4 creates no rows)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class IndexVersionStatus(StrEnum):
    BUILDING = "BUILDING"
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"
    FAILED = "FAILED"


class IndexVersion(Base):
    __tablename__ = "index_versions"
    __table_args__ = (
        UniqueConstraint("version_name", name="uk_index_versions_version_name"),
        UniqueConstraint(
            "qdrant_collection", name="uk_index_versions_qdrant_collection"
        ),
        UniqueConstraint("config_hash", name="uk_index_versions_config_hash"),
        CheckConstraint(
            "status IN ('BUILDING', 'ACTIVE', 'RETIRED', 'FAILED')",
            name="ck_index_versions_status_valid",
        ),
        CheckConstraint(
            "embedding_dimensions > 0",
            name="ck_index_versions_dimensions_positive",
        ),
        CheckConstraint(
            "chunk_size > 0",
            name="ck_index_versions_chunk_size_positive",
        ),
        CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size",
            name="ck_index_versions_overlap_range",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    version_name: Mapped[str] = mapped_column(String(150), nullable=False)
    qdrant_collection: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20, collation="utf8mb4_bin"),
        nullable=False,
        default=IndexVersionStatus.BUILDING.value,
    )
    embedding_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(100), nullable=False)
    embedding_dimensions: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    chunk_strategy: Mapped[str] = mapped_column(String(40), nullable=False)
    chunk_strategy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    chunk_size: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    chunk_overlap: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    sparse_algorithm: Mapped[str] = mapped_column(String(40), nullable=False)
    sparse_tokenizer: Mapped[str] = mapped_column(String(40), nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(mysql.JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
