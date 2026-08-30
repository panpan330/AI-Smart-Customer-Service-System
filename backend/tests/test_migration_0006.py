"""Migration 0006 tests: daily_usage_counters table (v0.8 daily quota)."""

from pathlib import Path

from alembic.script import ScriptDirectory

_BACKEND = Path(__file__).resolve().parents[1]

_HEAD = "6f35b071cfd2d5aff0baf29f"


def _scripts() -> ScriptDirectory:
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0006:
    def test_revision_chain(self):
        scripts = _scripts()
        assert scripts.get_heads() == [_HEAD]
        rev = scripts.get_revision(_HEAD)
        assert rev.down_revision == "9f4a7c2d1b6e"  # 0005

    def test_creates_daily_usage_counters(self):
        source = (
            _BACKEND
            / "alembic"
            / "versions"
            / "6f35b071cfd2d5aff0baf29f_create_daily_usage_counters.py"
        ).read_text(encoding="utf-8")
        assert 'op.create_table(\n        "daily_usage_counters"' in source
        assert "op.drop_table(\"daily_usage_counters\")" in source

    def test_primary_key_and_constraints(self):
        source = (
            _BACKEND
            / "alembic"
            / "versions"
            / "6f35b071cfd2d5aff0baf29f_create_daily_usage_counters.py"
        ).read_text(encoding="utf-8")
        for marker in (
            'sa.PrimaryKeyConstraint("user_id", "usage_date")',
            "fk_daily_usage_user",
            "ondelete=\"RESTRICT\"",
            "ck_daily_usage_question_count_nonneg",
        ):
            assert marker in source, marker

    def test_no_extra_migrations(self):
        scripts = _scripts()
        revisions = list(scripts.walk_revisions())
        assert len(revisions) == 6  # 0001..0006
