"""retrieval_results table ORM model (v0.7 per-run retrieval trajectory)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class RetrievalDecision(StrEnum):
    SELECTED = "SELECTED"
    DROPPED = "DROPPED"
    USED = "USED"


class RetrievalResultRow(Base):
    __tablename__ = "retrieval_results"
    __table_args__ = (
        Index(
            "ix_retrieval_results_run_rank",
            "answer_run_id",
            "final_rank",
        ),
        Index("ix_retrieval_results_chunk", "chunk_id"),
        CheckConstraint(
            "decision IN ('SELECTED', 'DROPPED', 'USED')",
            name="ck_retrieval_results_decision_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
    )
    answer_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "answer_runs.id", name="fk_retrieval_results_run", ondelete="CASCADE"
        ),
        nullable=False,
    )
    chunk_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "document_chunks.id", name="fk_retrieval_results_chunk", ondelete="SET NULL"
        ),
        nullable=True,
    )
    dense_rank: Mapped[int | None] = mapped_column(
        mysql.SMALLINT(unsigned=True), nullable=True
    )
    dense_score: Mapped[float | None] = mapped_column(
        mysql.DECIMAL(12, 8), nullable=True
    )
    bm25_rank: Mapped[int | None] = mapped_column(
        mysql.SMALLINT(unsigned=True), nullable=True
    )
    bm25_score: Mapped[float | None] = mapped_column(
        mysql.DECIMAL(12, 8), nullable=True
    )
    rrf_score: Mapped[float | None] = mapped_column(
        mysql.DECIMAL(12, 8), nullable=True
    )
    final_rank: Mapped[int] = mapped_column(
        mysql.SMALLINT(unsigned=True), nullable=False
    )
    decision: Mapped[str] = mapped_column(
        String(24, collation="utf8mb4_bin"), nullable=False
    )
    drop_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
