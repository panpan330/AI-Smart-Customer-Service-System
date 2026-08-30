"""Alembic 0002 migration and schema.sql consistency checks."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.db.models import chat_session, message, message_feedback  # noqa: F401

_BACKEND = Path(__file__).resolve().parents[1]


def _scripts():
    cfg = Config(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "alembic"))
    return ScriptDirectory.from_config(cfg)


class TestMigration0002:
    def test_revision_chain(self):
        heads = _scripts().get_heads()
        assert heads == ["6f35b071cfd2d5aff0baf29f"]
        rev = _scripts().get_revision("5bacd344b4eb")
        assert rev.down_revision == "86c11c058c26"
        base = _scripts().get_revision("86c11c058c26")
        assert base.down_revision is None

    def test_upgrade_creates_tables_in_order(self):
        path = _BACKEND / "alembic" / "versions" / "0002_create_conversation_tables.py"
        source = path.read_text(encoding="utf-8")
        assert source.index('op.create_table(\n        "chat_sessions"') < source.index(
            'op.create_table(\n        "messages"'
        )
        assert source.index('op.create_table(\n        "messages"') < source.index(
            'op.create_table(\n        "message_feedback"'
        )

    def test_downgrade_drops_in_reverse_order(self):
        path = _BACKEND / "alembic" / "versions" / "0002_create_conversation_tables.py"
        source = path.read_text(encoding="utf-8")
        assert source.index('op.drop_table("message_feedback"') < source.index(
            'op.drop_table("messages"'
        )
        assert source.index('op.drop_table("messages"') < source.index(
            'op.drop_table("chat_sessions"'
        )


class TestSchemaSqlConsistency:
    def test_schema_contains_all_three_tables_and_key_objects(self):
        schema = (_BACKEND / "database" / "schema.sql").read_text(encoding="utf-8")
        for name in ("users", "chat_sessions", "messages", "message_feedback"):
            assert f"CREATE TABLE IF NOT EXISTS `{name}`" in schema
        for obj in (
            "ix_chat_sessions_user_last_message",
            "ix_chat_sessions_user_status_updated",
            "uk_messages_session_sequence",
            "uk_message_feedback_user_message",
            "ix_message_feedback_assistant_message",
            "fk_chat_sessions_user",
            "fk_messages_session",
            "fk_message_feedback_user",
            "fk_message_feedback_message",
            "ck_chat_sessions_status_valid",
            "ck_messages_sequence_positive",
            "ck_messages_role_valid",
            "ck_messages_status_valid",
            "ck_message_feedback_rating_valid",
        ):
            assert obj in schema, f"missing {obj} in schema.sql"

    def test_schema_types_match_models(self):
        schema = (_BACKEND / "database" / "schema.sql").read_text(encoding="utf-8")
        assert "`sequence_no` INT UNSIGNED NOT NULL" in schema
        assert "`content` MEDIUMTEXT NOT NULL" in schema
        assert "`rating` TINYINT NOT NULL" in schema
        assert "`last_message_at` DATETIME(6) NULL" in schema
        assert "`role` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL" in schema
        assert "`status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL" in schema
        assert "`last_message_at` DESC" in schema
        assert "`updated_at` DESC" in schema
