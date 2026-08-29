"""create answer_runs, retrieval_results and message_citations tables

Revision ID: 9f4a7c2d1b6e
Revises: 3f6c9d2e1a4b
Create Date: 2026-09-10 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "9f4a7c2d1b6e"
down_revision: str | Sequence[str] | None = "3f6c9d2e1a4b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the three v0.7 RAG tables (FK order: runs -> results -> citations)."""
    op.create_table(
        "answer_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("user_message_id", sa.String(length=36), nullable=False),
        sa.Column("assistant_message_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("retrieval_query", mysql.TEXT, nullable=True),
        sa.Column("routed_knowledge_base_ids", mysql.JSON, nullable=True),
        sa.Column("index_version_id", sa.String(length=36), nullable=True),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("retrieval_config_version", sa.String(length=40), nullable=True),
        sa.Column("llm_provider", sa.String(length=40), nullable=True),
        sa.Column("llm_model", sa.String(length=100), nullable=True),
        sa.Column("retrieved_count", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("selected_source_count", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("input_tokens", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("output_tokens", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("first_token_latency_ms", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("total_latency_ms", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("first_token_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("completed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_message_id", name="uk_answer_runs_user_message"
        ),
        sa.UniqueConstraint(
            "assistant_message_id", name="uk_answer_runs_assistant_message"
        ),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name="uk_answer_runs_user_idempotency"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_answer_runs_user", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["chat_sessions.id"],
            name="fk_answer_runs_session",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_message_id"],
            ["messages.id"],
            name="fk_answer_runs_user_message",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["messages.id"],
            name="fk_answer_runs_assistant_message",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["index_version_id"],
            ["index_versions.id"],
            name="fk_answer_runs_index_version",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('ACCEPTED', 'RETRIEVING', 'GENERATING', 'COMPLETED', "
            "'FALLBACK', 'FAILED', 'CANCELLED')",
            name="ck_answer_runs_status_valid",
        ),
    )
    op.create_index(
        "ix_answer_runs_session_status", "answer_runs", ["session_id", "status"]
    )
    op.create_index("ix_answer_runs_created_at", "answer_runs", ["created_at"])

    op.create_table(
        "retrieval_results",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column("answer_run_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_id", sa.String(length=36), nullable=True),
        sa.Column("dense_rank", mysql.SMALLINT(unsigned=True), nullable=True),
        sa.Column("dense_score", mysql.DECIMAL(12, 8), nullable=True),
        sa.Column("bm25_rank", mysql.SMALLINT(unsigned=True), nullable=True),
        sa.Column("bm25_score", mysql.DECIMAL(12, 8), nullable=True),
        sa.Column("rrf_score", mysql.DECIMAL(12, 8), nullable=True),
        sa.Column("final_rank", mysql.SMALLINT(unsigned=True), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("drop_reason", sa.String(length=80), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["answer_run_id"],
            ["answer_runs.id"],
            name="fk_retrieval_results_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name="fk_retrieval_results_chunk",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "decision IN ('SELECTED', 'DROPPED', 'USED')",
            name="ck_retrieval_results_decision_valid",
        ),
    )
    op.create_index(
        "ix_retrieval_results_run_rank",
        "retrieval_results",
        ["answer_run_id", "final_rank"],
    )
    op.create_index("ix_retrieval_results_chunk", "retrieval_results", ["chunk_id"])

    op.create_table(
        "message_citations",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column("assistant_message_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("chunk_id", sa.String(length=36), nullable=True),
        sa.Column("source_no", mysql.SMALLINT(unsigned=True), nullable=False),
        sa.Column("citation_key", sa.String(length=20), nullable=False),
        sa.Column("document_name_snapshot", sa.String(length=255), nullable=False),
        sa.Column("snippet_snapshot", mysql.TEXT, nullable=False),
        sa.Column("heading_snapshot", sa.String(length=500), nullable=True),
        sa.Column("page_start", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("page_end", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assistant_message_id",
            "source_no",
            name="uk_message_citations_message_source",
        ),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["messages.id"],
            name="fk_message_citations_message",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_message_citations_document",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name="fk_message_citations_chunk",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "source_no > 0", name="ck_message_citations_source_positive"
        ),
    )
    op.create_index(
        "ix_message_citations_chunk", "message_citations", ["chunk_id"]
    )


def downgrade() -> None:
    """Drop the three v0.7 tables in reverse FK order."""
    op.drop_table("message_citations")
    op.drop_table("retrieval_results")
    op.drop_table("answer_runs")
