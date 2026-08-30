"""Migration 0008 tests: message_suggestions table (v1.1 follow-up suggestions)."""

from pathlib import Path

from alembic.script import ScriptDirectory

_BACKEND = Path(__file__).resolve().parents[1]

_HEAD = "b3d5f4902c11"
_SOURCE = (
    _BACKEND
    / "alembic"
    / "versions"
    / "b3d5f4902c11_create_message_suggestions.py"
)


def _scripts() -> ScriptDirectory:
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0008:
    def test_revision_chain(self):
        scripts = _scripts()
        assert scripts.get_heads() == [_HEAD]
        rev = scripts.get_revision(_HEAD)
        assert rev.down_revision == "a2c4e8b6d0f1"  # 0007

    def test_creates_message_suggestions(self):
        source = _SOURCE.read_text(encoding="utf-8")
        assert 'op.create_table(\n        "message_suggestions"' in source
        assert "op.drop_table(\"message_suggestions\")" in source

    def test_matches_frozen_schema(self):
        source = _SOURCE.read_text(encoding="utf-8")
        for marker in (
            'sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True',
            'sa.Column("assistant_message_id", mysql.CHAR(36)',
            'sa.Column("position", mysql.TINYINT(unsigned=True)',
            'sa.Column("content", sa.String(length=500)',
            'sa.Column("created_at", mysql.DATETIME(fsp=6)',
            "uk_message_suggestions_message_position",
            "fk_message_suggestions_message",
            "ck_message_suggestions_position_range",
            "ondelete=\"RESTRICT\"",
        ):
            assert marker in source, marker

    def test_no_extra_migrations(self):
        scripts = _scripts()
        revisions = list(scripts.walk_revisions())
        assert len(revisions) == 8  # 0001..0008
