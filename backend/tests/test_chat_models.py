"""ORM model tests: columns, MySQL types, FK, indexes, uniqueness, CHECK, enum casing."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.dialects import mysql

from app.db.models import chat_session, message, message_feedback
from app.db.models.chat_session import ChatSession
from app.db.models.message import Message
from app.db.models.message_feedback import MessageFeedback


def _index(table, name: str) -> Index:
    return next(ix for ix in table.indexes if ix.name == name)


def _unique(table, name: str) -> UniqueConstraint:
    return next(c for c in table.constraints if isinstance(c, UniqueConstraint) and c.name == name)


def _check(table, name: str) -> CheckConstraint:
    return next(c for c in table.constraints if isinstance(c, CheckConstraint) and c.name == name)


def _fk(table, name: str) -> ForeignKeyConstraint:
    return next(
        c
        for c in table.constraints
        if isinstance(c, ForeignKeyConstraint) and c.name == name
    )


class TestChatSessionModel:
    def test_columns_and_types(self):
        t = ChatSession.__table__
        assert t.c.id.type.length == 36
        assert t.c.user_id.nullable is False
        assert t.c.title.type.length == 200
        assert isinstance(t.c.last_message_at.type, mysql.DATETIME)
        assert t.c.last_message_at.type.fsp == 6
        assert isinstance(t.c.created_at.type, mysql.DATETIME)
        assert t.c.created_at.type.fsp == 6
        assert isinstance(t.c.updated_at.type, mysql.DATETIME)
        assert t.c.status.type.collation == "utf8mb4_bin"

    def test_status_enum_casing(self):
        assert chat_session.ChatSessionStatus.ACTIVE.value == "ACTIVE"
        assert chat_session.ChatSessionStatus.ARCHIVED.value == "ARCHIVED"
        assert ChatSession.__table__.c.status.default.arg == "ACTIVE"

    def test_indexes(self):
        t = ChatSession.__table__
        last = _index(t, "ix_chat_sessions_user_last_message")
        assert [e.name for e in last.columns] == ["user_id", "last_message_at"]
        assert last.expressions[0].name == "user_id"
        # DESC 方向：第二个表达式是 desc() 一元表达式，编译后以 DESC 结尾
        expr = last.expressions[1]
        assert expr.element.name == "last_message_at"
        assert str(expr.compile()).strip().endswith("DESC")
        updated = _index(t, "ix_chat_sessions_user_status_updated")
        assert [e.name for e in updated.columns] == ["user_id", "status", "updated_at"]
        assert str(updated.expressions[2].compile()).strip().endswith("DESC")

    def test_fk_and_check(self):
        t = ChatSession.__table__
        fk = _fk(t, "fk_chat_sessions_user")
        assert list(fk.columns) == [t.c.user_id]
        assert fk.elements[0].target_fullname == "users.id"
        assert fk.ondelete == "RESTRICT"
        ck = _check(t, "ck_chat_sessions_status_valid")
        assert "ARCHIVED" in ck.sqltext.text


class TestMessageModel:
    def test_columns_and_types(self):
        t = Message.__table__
        assert t.c.id.type.length == 36
        assert t.c.session_id.nullable is False
        assert isinstance(t.c.sequence_no.type, mysql.INTEGER)
        assert t.c.sequence_no.type.unsigned is True
        assert isinstance(t.c.content.type, mysql.MEDIUMTEXT)
        assert t.c.role.type.collation == "utf8mb4_bin"
        assert t.c.status.type.collation == "utf8mb4_bin"
        assert t.c.intent_code.type.length == 40
        assert t.c.finish_reason.type.length == 40
        assert isinstance(t.c.created_at.type, mysql.DATETIME)

    def test_enum_casing(self):
        assert message.MessageRole.USER.value == "USER"
        assert message.MessageRole.ASSISTANT.value == "ASSISTANT"
        assert message.MessageStatus.PENDING.value == "PENDING"
        assert message.MessageStatus.STREAMING.value == "STREAMING"
        assert message.MessageStatus.COMPLETED.value == "COMPLETED"
        assert message.MessageStatus.FAILED.value == "FAILED"
        assert message.MessageStatus.CANCELLED.value == "CANCELLED"

    def test_unique_and_checks(self):
        t = Message.__table__
        uk = _unique(t, "uk_messages_session_sequence")
        assert [c.name for c in uk.columns] == ["session_id", "sequence_no"]
        assert "sequence_no > 0" in _check(t, "ck_messages_sequence_positive").sqltext.text
        assert "ASSISTANT" in _check(t, "ck_messages_role_valid").sqltext.text
        assert "CANCELLED" in _check(t, "ck_messages_status_valid").sqltext.text

    def test_fk(self):
        t = Message.__table__
        fk = _fk(t, "fk_messages_session")
        assert fk.elements[0].target_fullname == "chat_sessions.id"
        assert fk.ondelete == "RESTRICT"


class TestMessageFeedbackModel:
    def test_columns_and_types(self):
        t = MessageFeedback.__table__
        assert t.c.id.type.length == 36
        assert t.c.user_id.nullable is False
        assert t.c.assistant_message_id.nullable is False
        assert isinstance(t.c.rating.type, mysql.TINYINT)
        assert t.c.comment.type.length == 1000
        assert t.c.comment.nullable is True

    def test_rating_enum(self):
        assert message_feedback.FeedbackRating.LIKE.value == "like"
        assert message_feedback.FeedbackRating.DISLIKE.value == "dislike"

    def test_unique_index_and_checks(self):
        t = MessageFeedback.__table__
        uk = _unique(t, "uk_message_feedback_user_message")
        assert [c.name for c in uk.columns] == ["user_id", "assistant_message_id"]
        idx = _index(t, "ix_message_feedback_assistant_message")
        assert idx.columns[0].name == "assistant_message_id"
        ck = _check(t, "ck_message_feedback_rating_valid")
        assert "1" in ck.sqltext.text and "-1" in ck.sqltext.text

    def test_fks(self):
        t = MessageFeedback.__table__
        user_fk = _fk(t, "fk_message_feedback_user")
        assert user_fk.elements[0].target_fullname == "users.id"
        assert user_fk.ondelete == "RESTRICT"
        msg_fk = _fk(t, "fk_message_feedback_message")
        assert msg_fk.elements[0].target_fullname == "messages.id"
        assert msg_fk.ondelete == "CASCADE"
