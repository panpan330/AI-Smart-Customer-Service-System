"""Alembic 0004 migration and schema.sql consistency checks."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.db.models import document_chunk  # noqa: F401

_BACKEND = Path(__file__).resolve().parents[1]


def _scripts():
    cfg = Config(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0004:
    def test_revision_chain(self):
        scripts = _scripts()
        assert scripts.get_heads() == ["6f35b071cfd2d5aff0baf29f"]
        rev = scripts.get_revision("9f4a7c2d1b6e")
        assert rev.down_revision == "3f6c9d2e1a4b"

    def test_only_document_chunks_created(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0004_create_document_chunks.py"
        ).read_text(encoding="utf-8")
        assert 'op.create_table(\n        "document_chunks"' in source
        for forbidden in ("answer_runs", "retrieval_results", "message_citations"):
            assert f'"{forbidden}"' not in source

    def test_downgrade_only_drops_table(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0004_create_document_chunks.py"
        ).read_text(encoding="utf-8")
        assert 'op.drop_table("document_chunks")' in source
        assert source.index("def downgrade") < source.index('op.drop_table("document_chunks")')

    def test_orm_columns_match_contract(self):
        from app.db.base import Base

        table = Base.metadata.tables["document_chunks"]
        cols = {c.name: c for c in table.columns}
        assert cols["id"].primary_key
        assert cols["document_id"].nullable is False
        assert cols["index_version_id"].nullable is False
        assert cols["chunk_index"].type.__class__.__name__ == "INTEGER"
        assert cols["content"].type.__class__.__name__ == "MEDIUMTEXT"
        assert cols["token_count"].nullable is True
        assert cols["page_start"].nullable is True
        assert not cols["char_count"].nullable
        unique = {c.name for c in table.constraints if c.name}
        assert "uk_document_chunks_doc_version_index" in unique
        fks = {fk.target_fullname for fk in table.foreign_keys}
        assert "documents.id" in fks
        assert "index_versions.id" in fks

    def test_schema_sql_contains_chunks_table(self):
        schema = (
            _BACKEND / "database" / "schema.sql"
        ).read_text(encoding="utf-8")
        assert "CREATE TABLE IF NOT EXISTS `document_chunks`" in schema
        assert "uk_document_chunks_doc_version_index" in schema
        assert "fk_document_chunks_document" in schema
