"""ORM model tests for the four v0.4 tables: types, generated column, FK, UK, CHECK, DESC index."""

from sqlalchemy import CheckConstraint, Computed, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.dialects import mysql

from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase


def _index(table, name: str) -> Index:
    return next(ix for ix in table.indexes if ix.name == name)


def _unique(table, name: str) -> UniqueConstraint:
    return next(
        c for c in table.constraints if isinstance(c, UniqueConstraint) and c.name == name
    )


def _check(table, name: str) -> CheckConstraint:
    return next(
        c for c in table.constraints if isinstance(c, CheckConstraint) and c.name == name
    )


def _fk(table, name: str) -> ForeignKeyConstraint:
    return next(
        c for c in table.constraints if isinstance(c, ForeignKeyConstraint) and c.name == name
    )


class TestKnowledgeBaseModel:
    def test_columns(self):
        t = KnowledgeBase.__table__
        assert t.c.id.type.length == 36
        assert t.c.name.type.length == 150
        assert t.c.name.nullable is False
        assert isinstance(t.c.description.type, mysql.TEXT)
        from sqlalchemy import JSON

        assert isinstance(t.c.routing_keywords.type, JSON)
        assert t.c.status.type.collation == "utf8mb4_bin"
        assert isinstance(t.c.created_at.type, mysql.DATETIME)
        assert t.c.created_at.type.fsp == 6

    def test_unique_check_fk(self):
        t = KnowledgeBase.__table__
        assert _unique(t, "uk_knowledge_bases_name").columns[0].name == "name"
        assert "ARCHIVED" in _check(t, "ck_knowledge_bases_status_valid").sqltext.text
        fk = _fk(t, "fk_knowledge_bases_created_by")
        assert fk.elements[0].target_fullname == "users.id"
        assert fk.ondelete == "RESTRICT"

    def test_desc_index(self):
        t = KnowledgeBase.__table__
        ix = _index(t, "ix_knowledge_bases_status_created")
        assert [e.name for e in ix.columns] == ["status", "created_at"]
        assert str(ix.expressions[1].compile()).strip().endswith("DESC")


class TestIndexVersionModel:
    def test_columns_and_uniques(self):
        t = IndexVersion.__table__
        assert t.c.version_name.type.length == 150
        assert t.c.qdrant_collection.type.length == 255
        assert isinstance(t.c.config_json.type, mysql.JSON)
        assert t.c.config_hash.type.length == 64
        assert _unique(t, "uk_index_versions_version_name")
        assert _unique(t, "uk_index_versions_qdrant_collection")
        assert _unique(t, "uk_index_versions_config_hash")

    def test_checks(self):
        t = IndexVersion.__table__
        assert "ACTIVE" in _check(
            t, "ck_index_versions_status_valid"
        ).sqltext.text
        assert "embedding_dimensions > 0" in _check(
            t, "ck_index_versions_dimensions_positive"
        ).sqltext.text
        assert "chunk_size > 0" in _check(
            t, "ck_index_versions_chunk_size_positive"
        ).sqltext.text
        assert "chunk_overlap >= 0" in _check(
            t, "ck_index_versions_overlap_range"
        ).sqltext.text
        assert "chunk_overlap < chunk_size" in _check(
            t, "ck_index_versions_overlap_range"
        ).sqltext.text

    def test_activated_at_nullable(self):
        assert IndexVersion.__table__.c.activated_at.nullable is True


class TestDocumentModel:
    def test_columns(self):
        t = Document.__table__
        assert t.c.original_name.type.length == 255
        assert t.c.file_extension.type.length == 10
        assert isinstance(t.c.file_size.type, mysql.BIGINT)
        assert t.c.storage_key.type.length == 512
        assert t.c.content_hash.type.length == 64
        assert t.c.status.type.collation == "utf8mb4_bin"
        assert t.c.chunk_count.nullable is False
        assert t.c.chunk_count.default.arg == 0

    def test_generated_column(self):
        col = Document.__table__.c.active_content_hash
        assert isinstance(col.computed, Computed)
        assert "DELETED" in str(col.computed.sqltext)
        assert col.computed.persisted is True
        assert col.nullable is True

    def test_unique_check_fks(self):
        t = Document.__table__
        uk = _unique(t, "uk_documents_kb_active_hash")
        assert [c.name for c in uk.columns] == ["knowledge_base_id", "active_content_hash"]
        assert "DELETE_FAILED" in _check(
            t, "ck_documents_status_valid"
        ).sqltext.text
        assert (
            _fk(t, "fk_documents_knowledge_base").elements[0].target_fullname
            == "knowledge_bases.id"
        )
        assert (
            _fk(t, "fk_documents_uploaded_by").elements[0].target_fullname
            == "users.id"
        )
        assert (
            _fk(t, "fk_documents_active_index_version").elements[0].target_fullname
            == "index_versions.id"
        )

    def test_indexes(self):
        t = Document.__table__
        ix = _index(t, "ix_documents_kb_status_created")
        assert [e.name for e in ix.columns] == ["knowledge_base_id", "status", "created_at"]
        assert str(ix.expressions[2].compile()).strip().endswith("DESC")
        assert (
            _index(t, "ix_documents_active_index_version").columns[0].name
            == "active_index_version_id"
        )


class TestDocumentJobModel:
    def test_columns(self):
        t = DocumentJob.__table__
        assert t.c.operation.type.collation == "utf8mb4_bin"
        assert t.c.status.type.collation == "utf8mb4_bin"
        assert t.c.idempotency_key.type.length == 200
        assert t.c.lease_owner.type.length == 100
        assert t.c.target_index_version_id.nullable is True
        assert t.c.attempt_count.nullable is False
        assert t.c.max_attempts.nullable is False

    def test_unique_checks_fks(self):
        t = DocumentJob.__table__
        assert _unique(t, "uk_document_jobs_idempotency_key").columns[0].name == "idempotency_key"
        assert "OCR" in _check(t, "ck_document_jobs_operation_valid").sqltext.text
        assert "CANCELLED" in _check(t, "ck_document_jobs_status_valid").sqltext.text
        assert "attempt_count >= 0" in _check(
            t, "ck_document_jobs_attempt_non_negative"
        ).sqltext.text
        assert "max_attempts > 0" in _check(
            t, "ck_document_jobs_max_attempts_positive"
        ).sqltext.text
        fk_doc = _fk(t, "fk_document_jobs_document")
        assert fk_doc.elements[0].target_fullname == "documents.id"
        assert fk_doc.ondelete == "CASCADE"
        fk_ver = _fk(t, "fk_document_jobs_target_index_version")
        assert fk_ver.elements[0].target_fullname == "index_versions.id"
        assert fk_ver.ondelete == "RESTRICT"

    def test_indexes(self):
        t = DocumentJob.__table__
        claim = _index(t, "ix_document_jobs_claim")
        assert [e.name for e in claim.columns] == ["status", "available_at", "lease_expires_at"]
        assert _index(t, "ix_document_jobs_document").columns[0].name == "document_id"
