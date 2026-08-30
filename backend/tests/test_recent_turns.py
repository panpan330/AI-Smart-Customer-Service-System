"""Recent completed turns test: only complete USER+ASSISTANT pairs."""

from app.db.models.message import Message
from app.db.models.user import utc_now
from app.repositories.conversation_repository import ConversationRepository
from tests.fake_conversation_session import FakeSession

SESSION = "22222222-2222-4222-8222-222222222222"
OTHER_SESSION = "33333333-3333-4333-8333-333333333333"


def _msg(sid: str, seq: int, role: str, status: str, content: str) -> Message:
    return Message(
        id=f"m-{sid[:8]}-{seq}",
        session_id=sid,
        sequence_no=seq,
        role=role,
        content=content,
        status=status,
        intent_code=None,
        finish_reason=None,
        created_at=utc_now(),
        updated_at=utc_now(),
    )


class TestRecentCompletedTurns:
    async def test_only_complete_pairs_included(self):
        session = FakeSession()
        session.messages = {
            m.id: m
            for m in [
                _msg(SESSION, 1, "USER", "COMPLETED", "问1"),
                _msg(SESSION, 2, "ASSISTANT", "COMPLETED", "答1"),
                _msg(SESSION, 3, "USER", "COMPLETED", "问2"),
                _msg(SESSION, 4, "ASSISTANT", "FAILED", "答2"),  # 不完整对
            ]
        }
        repo = ConversationRepository(session)
        turns = await repo.list_recent_completed_turns(SESSION, 5, 4)
        assert [t.role for t in turns] == ["user", "assistant"]
        assert [t.content for t in turns] == ["问1", "答1"]

    async def test_failed_messages_skipped(self):
        session = FakeSession()
        session.messages = {
            m.id: m
            for m in [
                _msg(SESSION, 1, "USER", "FAILED", "坏问"),
                _msg(SESSION, 2, "ASSISTANT", "COMPLETED", "答"),
            ]
        }
        repo = ConversationRepository(session)
        turns = await repo.list_recent_completed_turns(SESSION, 3, 4)
        assert turns == []

    async def test_strict_session_isolation(self):
        session = FakeSession()
        session.messages = {
            m.id: m
            for m in [
                _msg(SESSION, 1, "USER", "COMPLETED", "A问"),
                _msg(SESSION, 2, "ASSISTANT", "COMPLETED", "A答"),
                _msg(OTHER_SESSION, 1, "USER", "COMPLETED", "B问"),
                _msg(OTHER_SESSION, 2, "ASSISTANT", "COMPLETED", "B答"),
            ]
        }
        repo = ConversationRepository(session)
        turns = await repo.list_recent_completed_turns(SESSION, 3, 4)
        assert [t.content for t in turns] == ["A问", "A答"]

    async def test_turn_limit(self):
        session = FakeSession()
        messages = {}
        for i in range(1, 7):  # 3 轮
            messages[f"u{i}"] = _msg(SESSION, i * 2 - 1, "USER", "COMPLETED", f"问{i}")
            messages[f"a{i}"] = _msg(SESSION, i * 2, "ASSISTANT", "COMPLETED", f"答{i}")
        session.messages = messages
        repo = ConversationRepository(session)
        turns = await repo.list_recent_completed_turns(SESSION, 7, 2)
        # 只取最近 2 轮（4 条）
        assert len(turns) == 4
        assert [t.content for t in turns] == ["问2", "答2", "问3", "答3"]

    async def test_zero_turns(self):
        session = FakeSession()
        repo = ConversationRepository(session)
        turns = await repo.list_recent_completed_turns(SESSION, 1, 0)
        assert turns == []
