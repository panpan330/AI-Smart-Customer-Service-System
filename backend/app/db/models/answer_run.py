"""answer_runs table ORM model (v0.7 RAG execution record)."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import utc_now


class AnswerRunStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    RETRIEVING = "RETRIEVING"
    GENERATING = "GENERATING"
    COMPLETED = "COMPLETED"
    FALLBACK = "FALLBACK"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class AnswerRun(Base):
    __tablename__ = "answer_runs"
    __table_args__ = (
        UniqueConstraint("user_message_id", name="uk_answer_runs_user_message"),
        UniqueConstraint(
            "assistant_message_id", name="uk_answer_runs_assistant_message"
        ),
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uk_answer_runs_user_idempotency",
        ),
        Index(
            "ix_answer_runs_session_status", "session_id", "status"
        ),
        Index("ix_answer_runs_created_at", "created_at"),
        CheckConstraint(
            "status IN ('ACCEPTED', 'RETRIEVING', 'GENERATING', 'COMPLETED', "
            "'FALLBACK', 'FAILED', 'CANCELLED')",
            name="ck_answer_runs_status_valid",
        ),
        CheckConstraint(
            "prompt_version IS NOT NULL",
            name="ck_answer_runs_prompt_version_present",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", name="fk_answer_runs_user", ondelete="RESTRICT"),
        nullable=False,
    )
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey(
            "chat_sessions.id", name="fk_answer_runs_session", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    user_message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", name="fk_answer_runs_user_message", ondelete="RESTRICT"),
        nullable=False,
    )
    assistant_message_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "messages.id", name="fk_answer_runs_assistant_message", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24, collation="utf8mb4_bin"), nullable=False
    )
    retrieval_query: Mapped[str | None] = mapped_column(mysql.TEXT, nullable=True)
    routed_knowledge_base_ids: Mapped[list[str] | None] = mapped_column(
        mysql.JSON, nullable=True
    )
    index_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey(
            "index_versions.id",
            name="fk_answer_runs_index_version",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    retrieval_config_version: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )
    llm_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    retrieved_count: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    selected_source_count: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    input_tokens: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    output_tokens: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    first_token_latency_ms: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    total_latency_ms: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
    first_token_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=False, default=utc_now
    )
