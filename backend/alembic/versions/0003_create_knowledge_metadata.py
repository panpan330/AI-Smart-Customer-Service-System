"""create knowledge_bases, index_versions, documents and document_jobs tables

Revision ID: 27b9b0125f7d
Revises: 5bacd344b4eb
Create Date: 2026-09-02 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '27b9b0125f7d'
down_revision: str | Sequence[str] | None = '5bacd344b4eb'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create knowledge_bases -> index_versions -> documents -> document_jobs."""
    op.create_table(
        "knowledge_bases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", mysql.TEXT, nullable=False),
        sa.Column("routing_keywords", mysql.JSON, nullable=False),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uk_knowledge_bases_name"),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_knowledge_bases_created_by",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="ck_knowledge_bases_status_valid",
        ),
    )
    op.create_index(
        "ix_knowledge_bases_status_created",
        "knowledge_bases",
        ["status", sa.text("created_at DESC")],
    )

    op.create_table(
        "index_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("version_name", sa.String(length=150), nullable=False),
        sa.Column("qdrant_collection", sa.String(length=255), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("embedding_provider", sa.String(length=40), nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=False),
        sa.Column("embedding_dimensions", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("chunk_strategy", sa.String(length=40), nullable=False),
        sa.Column("chunk_strategy_version", sa.String(length=40), nullable=False),
        sa.Column("chunk_size", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("chunk_overlap", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("sparse_algorithm", sa.String(length=40), nullable=False),
        sa.Column("sparse_tokenizer", sa.String(length=40), nullable=False),
        sa.Column("config_json", mysql.JSON, nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("activated_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_name", name="uk_index_versions_version_name"),
        sa.UniqueConstraint(
            "qdrant_collection", name="uk_index_versions_qdrant_collection"
        ),
        sa.UniqueConstraint("config_hash", name="uk_index_versions_config_hash"),
        sa.CheckConstraint(
            "status IN ('BUILDING', 'ACTIVE', 'RETIRED', 'FAILED')",
            name="ck_index_versions_status_valid",
        ),
        sa.CheckConstraint(
            "embedding_dimensions > 0",
            name="ck_index_versions_dimensions_positive",
        ),
        sa.CheckConstraint(
            "chunk_size > 0",
            name="ck_index_versions_chunk_size_positive",
        ),
        sa.CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size",
            name="ck_index_versions_overlap_range",
        ),
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("file_extension", sa.String(length=10), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_size", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "active_content_hash",
            mysql.CHAR(64),
            sa.Computed(
                "CASE WHEN status <> 'DELETED' THEN content_hash ELSE NULL END",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.Column("active_index_version_id", sa.String(length=36), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("parser_version", sa.String(length=40), nullable=True),
        sa.Column("chunk_count", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("failure_stage", sa.String(length=40), nullable=True),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("indexed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("deleted_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "knowledge_base_id",
            "active_content_hash",
            name="uk_documents_kb_active_hash",
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_base_id"],
            ["knowledge_bases.id"],
            name="fk_documents_knowledge_base",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["users.id"],
            name="fk_documents_uploaded_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["active_index_version_id"],
            ["index_versions.id"],
            name="fk_documents_active_index_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('PROCESSING', 'READY', 'FAILED', 'DELETING', 'DELETE_FAILED', 'DELETED')",
            name="ck_documents_status_valid",
        ),
    )
    op.create_index(
        "ix_documents_kb_status_created",
        "documents",
        ["knowledge_base_id", "status", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_documents_active_index_version",
        "documents",
        ["active_index_version_id"],
    )

    op.create_table(
        "document_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("target_index_version_id", sa.String(length=36), nullable=True),
        sa.Column(
            "operation",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("attempt_count", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("max_attempts", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("available_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("lease_owner", sa.String(length=100), nullable=True),
        sa.Column("lease_expires_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_error_code", sa.String(length=40), nullable=True),
        sa.Column("last_error_message", sa.String(length=500), nullable=True),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("finished_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idempotency_key", name="uk_document_jobs_idempotency_key"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_jobs_document",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_index_version_id"],
            ["index_versions.id"],
            name="fk_document_jobs_target_index_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "operation IN ('INDEX', 'DELETE', 'OCR')",
            name="ck_document_jobs_operation_valid",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'RETRY_WAIT', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_document_jobs_status_valid",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_document_jobs_attempt_non_negative",
        ),
        sa.CheckConstraint(
            "max_attempts > 0",
            name="ck_document_jobs_max_attempts_positive",
        ),
    )
    op.create_index(
        "ix_document_jobs_claim",
        "document_jobs",
        ["status", "available_at", "lease_expires_at"],
    )
    op.create_index(
        "ix_document_jobs_document",
        "document_jobs",
        ["document_id"],
    )


def downgrade() -> None:
    """Drop document_jobs -> documents -> index_versions -> knowledge_bases."""
    op.drop_index("ix_document_jobs_document", table_name="document_jobs")
    op.drop_index("ix_document_jobs_claim", table_name="document_jobs")
    op.drop_table("document_jobs")
    op.drop_index("ix_documents_active_index_version", table_name="documents")
    op.drop_index("ix_documents_kb_status_created", table_name="documents")
    op.drop_table("documents")
    op.drop_table("index_versions")
    op.drop_index("ix_knowledge_bases_status_created", table_name="knowledge_bases")
    op.drop_table("knowledge_bases")
