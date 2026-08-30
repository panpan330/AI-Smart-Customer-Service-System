"""Migration 0007 tests: retrieval_results score columns -> DOUBLE (v1.0.0)."""

from pathlib import Path

from alembic.script import ScriptDirectory

_BACKEND = Path(__file__).resolve().parents[1]

_HEAD = "a2c4e8b6d0f1"
_SOURCE = (
    _BACKEND
    / "alembic"
    / "versions"
    / "a2c4e8b6d0f1_widen_retrieval_scores.py"
)


def _scripts() -> ScriptDirectory:
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0007:
    def test_revision_chain(self):
        scripts = _scripts()
        assert scripts.get_heads() == [_HEAD]
        rev = scripts.get_revision(_HEAD)
        assert rev.down_revision == "6f35b071cfd2d5aff0baf29f"  # 0006

    def test_switches_score_columns_to_double(self):
        source = _SOURCE.read_text(encoding="utf-8")
        for column in ("dense_score", "bm25_score", "rrf_score"):
            assert f'"{column}"' in source
        assert "type_=mysql.DOUBLE" in source
        assert "existing_type=mysql.DECIMAL(12, 8)" in source

    def test_downgrade_restores_decimal(self):
        source = _SOURCE.read_text(encoding="utf-8")
        assert "type_=mysql.DECIMAL(12, 8)" in source

    def test_no_extra_migrations(self):
        scripts = _scripts()
        revisions = list(scripts.walk_revisions())
        assert len(revisions) == 7  # 0001..0007
