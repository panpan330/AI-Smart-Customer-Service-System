"""create document_chunks table

Revision ID: 3f6c9d2e1a4b
Revises: 27b9b0125f7d
Create Date: 2026-09-04 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '3f6c9d2e1a4b'
down_revision: str | Sequence[str] | None = '27b9b0125f7d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create document_chunks with stable unique (document, version, index)."""
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("index_version_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_index", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("heading", sa.String(length=500), nullable=True),
        sa.Column("page_start", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("page_end", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("content", mysql.MEDIUMTEXT, nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("char_count", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("token_count", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("metadata_json", mysql.JSON, nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "index_version_id",
            "chunk_index",
            name="uk_document_chunks_doc_version_index",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_chunks_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["index_version_id"],
            ["index_versions.id"],
            name="fk_document_chunks_index_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_index_non_negative",
        ),
        sa.CheckConstraint(
            "char_count > 0",
            name="ck_document_chunks_char_count_positive",
        ),
    )
    op.create_index(
        "ix_document_chunks_version_document",
        "document_chunks",
        ["index_version_id", "document_id"],
    )


def downgrade() -> None:
    """Drop only the document_chunks table, in reverse order."""
    op.drop_index("ix_document_chunks_version_document", table_name="document_chunks")
    op.drop_table("document_chunks")
