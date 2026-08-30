"""Migration 0005 tests: revision chain and the three v0.7 tables."""

from pathlib import Path

from alembic.script import ScriptDirectory

_BACKEND = Path(__file__).resolve().parents[1]


def _scripts() -> ScriptDirectory:
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0005:
    def test_revision_chain(self):
        scripts = _scripts()
        assert scripts.get_heads() == ["6f35b071cfd2d5aff0baf29f"]  # 0006 head
        rev = scripts.get_revision("9f4a7c2d1b6e")
        assert rev.down_revision == "3f6c9d2e1a4b"

    def test_creates_three_tables_in_order(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0005_create_answer_tables.py"
        ).read_text(encoding="utf-8")
        assert 'op.create_table(\n        "answer_runs"' in source
        assert 'op.create_table(\n        "retrieval_results"' in source
        assert 'op.create_table(\n        "message_citations"' in source
        # 升级顺序：runs -> results -> citations；降级反序
        order = [
            source.index('"answer_runs"'),
            source.index('"retrieval_results"'),
            source.index('"message_citations"'),
        ]
        assert order == sorted(order)
        downgrade = source.index("def downgrade")
        assert downgrade > source.index('"message_citations"')

    def test_answer_runs_constraints(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0005_create_answer_tables.py"
        ).read_text(encoding="utf-8")
        for marker in (
            "uk_answer_runs_user_idempotency",
            "uk_answer_runs_user_message",
            "uk_answer_runs_assistant_message",
            "ck_answer_runs_status_valid",
            "fk_answer_runs_session",
            "ondelete=\"SET NULL\"",
        ):
            assert marker in source, marker

    def test_retrieval_results_cascade_and_decision(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0005_create_answer_tables.py"
        ).read_text(encoding="utf-8")
        assert "fk_retrieval_results_run" in source
        assert 'ondelete="CASCADE"' in source
        assert "ck_retrieval_results_decision_valid" in source
        assert "ix_retrieval_results_run_rank" in source

    def test_message_citations_unique_source(self):
        source = (
            _BACKEND / "alembic" / "versions" / "0005_create_answer_tables.py"
        ).read_text(encoding="utf-8")
        assert "uk_message_citations_message_source" in source
        assert "fk_message_citations_chunk" in source

    def test_no_extra_migrations(self):
        scripts = _scripts()
        revisions = list(scripts.walk_revisions())
        assert len(revisions) == 6  # 0001..0006
