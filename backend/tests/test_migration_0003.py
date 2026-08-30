"""Alembic 0003 migration and schema.sql consistency checks."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

_BACKEND = Path(__file__).resolve().parents[1]


def _scripts():
    cfg = Config(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0003:
    def test_revision_chain(self):
        heads = _scripts().get_heads()
        assert heads == ["6f35b071cfd2d5aff0baf29f"]
        rev = _scripts().get_revision("27b9b0125f7d")
        assert rev.down_revision == "5bacd344b4eb"
        next_rev = _scripts().get_revision("3f6c9d2e1a4b")
        assert next_rev.down_revision == "27b9b0125f7d"

    def test_upgrade_order(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0003_create_knowledge_metadata.py"
        ).read_text(encoding="utf-8")
        assert source.index('op.create_table(\n        "knowledge_bases"') < source.index(
            'op.create_table(\n        "index_versions"'
        )
        assert source.index('op.create_table(\n        "index_versions"') < source.index(
            'op.create_table(\n        "documents"'
        )
        assert source.index('op.create_table(\n        "documents"') < source.index(
            'op.create_table(\n        "document_jobs"'
        )

    def test_downgrade_reverse_order(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0003_create_knowledge_metadata.py"
        ).read_text(encoding="utf-8")
        assert source.index('op.drop_table("document_jobs"') < source.index(
            'op.drop_table("documents"'
        )
        assert source.index('op.drop_table("documents"') < source.index(
            'op.drop_table("index_versions"'
        )
        assert source.index('op.drop_table("index_versions"') < source.index(
            'op.drop_table("knowledge_bases"'
        )

    def test_no_extra_tables(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0003_create_knowledge_metadata.py"
        ).read_text(encoding="utf-8")
        for forbidden in ("document_chunks", "answer_runs", "citation", "suggestion", "usage"):
            assert forbidden not in source


class TestSchemaSqlConsistency:
    def test_schema_contains_all_tables_and_objects(self):
        schema = (_BACKEND / "database" / "schema.sql").read_text(encoding="utf-8")
        for table in (
            "users",
            "chat_sessions",
            "messages",
            "message_feedback",
            "knowledge_bases",
            "index_versions",
            "documents",
            "document_jobs",
        ):
            assert f"CREATE TABLE IF NOT EXISTS `{table}`" in schema
        for obj in (
            "uk_knowledge_bases_name",
            "ix_knowledge_bases_status_created",
            "uk_index_versions_version_name",
            "uk_index_versions_qdrant_collection",
            "uk_index_versions_config_hash",
            "uk_documents_kb_active_hash",
            "ix_documents_kb_status_created",
            "ix_documents_active_index_version",
            "uk_document_jobs_idempotency_key",
            "ix_document_jobs_claim",
            "ix_document_jobs_document",
            (
                "GENERATED ALWAYS AS (CASE WHEN `status` <> 'DELETED' "
                "THEN `content_hash` ELSE NULL END) STORED"
            ),
        ):
            assert obj in schema, f"missing {obj}"

    def test_schema_has_no_seed_data(self):
        schema = (_BACKEND / "database" / "schema.sql").read_text(encoding="utf-8")
        assert "INSERT INTO" not in schema.upper()
        assert "index version" not in schema.lower() or "version_name" in schema
