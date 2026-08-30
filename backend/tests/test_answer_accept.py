"""Answer accept transaction tests (v0.7 §4): idempotency, locks, KB pick, stale."""

from datetime import timedelta

import pytest

from app.core.config import Settings
from app.core.errors import (
    IdempotencyKeyReusedError,
    IdempotentRequestTerminalError,
    RequestInProgressError,
    SessionBusyError,
    SessionNotFoundError,
)
from app.db.models.document import Document
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.user import utc_now
from app.services.answer_service import AnswerService
from tests.fake_answer_session import FakeSession
from tests.fake_conversation_session import make_user

KB_A = "22222222-2222-4222-8222-222222222222"
KB_B = "33333333-3333-4333-8333-333333333333"
SESSION = "44444444-4444-4444-8444-444444444444"
USER = "11111111-1111-1111-1111-111111111111"
KEY = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def _settings(**kw) -> Settings:
    base = dict(
        answer_run_stale_seconds=180,
        qwen_read_timeout_seconds=90,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


class FakeFactory:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def __call__(self):
        return _Ctx(self._session)


class _Ctx:
    def __init__(self, session) -> None:
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return False


def _seed(
    session: FakeSession,
    *,
    kb_ids: list[str] | None = None,
    session_status: str = "ACTIVE",
) -> None:
    user = make_user(USER)
    session.users[user.id] = user
    session.sessions[SESSION] = type(
        "S", (), {"id": SESSION, "user_id": USER, "status": session_status}
    )()
    # 用真实 ChatSession
    from app.db.models.chat_session import ChatSession

    session.sessions[SESSION] = ChatSession(
        id=SESSION, user_id=USER, title="t", status=session_status
    )
    for kb_id in (kb_ids if kb_ids is not None else [KB_A]):
        session.knowledge_bases[kb_id] = KnowledgeBase(
            id=kb_id, name=kb_id[:4], description="d", routing_keywords=[], status="ACTIVE"
        )
        session.documents[f"doc-{kb_id}"] = Document(
            id=f"doc-{kb_id}",
            knowledge_base_id=kb_id,
            uploaded_by=USER,
            original_name="a.txt",
            file_extension=".txt",
            mime_type="text/plain",
            file_size=4,
            storage_key="k",
            content_hash="h" * 64,
            status="READY",
            chunk_count=1,
        )


def _service(session: FakeSession, settings: Settings | None = None) -> AnswerService:
    return AnswerService(  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
        settings=settings or _settings(),
        orchestrator=None,  # accept 不使用 orchestrator
    )


def _hash(session_id: str, question: str) -> str:
    return AnswerService.request_hash_of(session_id, question)


class TestAcceptSuccess:
    async def test_creates_messages_and_run(self):
        session = FakeSession()
        _seed(session)
        service = _service(session)
        outcome = await service.accept(
            USER, SESSION, " 保修期多久  ", KEY, _hash(SESSION, "保修期多久")
        )
        assert outcome.replay is None
        run = session.answer_runs[outcome.run_id]
        assert run.status == "ACCEPTED"
        assert run.routed_knowledge_base_ids == [KB_A]
        assert run.retrieval_query == "保修期多久"
        msgs = sorted(session.messages.values(), key=lambda m: m.sequence_no)
        assert [m.role for m in msgs] == ["USER", "ASSISTANT"]
        assert msgs[0].status == "COMPLETED"
        assert msgs[1].status == "PENDING"
        assert run.user_message_id == msgs[0].id
        assert run.assistant_message_id == msgs[1].id

    async def test_zero_answerable_kb_continues(self):
        session = FakeSession()
        _seed(session, kb_ids=[])
        service = _service(session)
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        assert session.answer_runs[outcome.run_id].routed_knowledge_base_ids == []

    async def test_multiple_kbs_rejected_before_create(self):
        session = FakeSession()
        _seed(session, kb_ids=[KB_A, KB_B])
        service = _service(session)
        # v1.2 自动路由：多库不再返回 KNOWLEDGE_BASE_SELECTION_REQUIRED，
        # accept 记录候选知识库（实际选中的 1-2 个在检索阶段动态确定并回写）。
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        assert outcome.replay is None
        run = session.answer_runs[outcome.run_id]
        assert run.status == "ACCEPTED"
        assert set(run.routed_knowledge_base_ids or []) == {KB_A, KB_B}
        assert len(session.messages) == 2

    async def test_missing_and_archived_session_404(self):
        session = FakeSession()
        _seed(session)
        service = _service(session)
        with pytest.raises(SessionNotFoundError):
            await service.accept(
                USER, "99999999-9999-9999-9999-999999999999", "q", KEY, _hash("x", "q")
            )
        session2 = FakeSession()
        _seed(session2, session_status="ARCHIVED")
        service2 = _service(session2)
        with pytest.raises(SessionNotFoundError):
            await service2.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))


class TestIdempotency:
    async def _completed_run(self, session: FakeSession) -> None:
        _seed(session)
        service = _service(session)
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        run = session.answer_runs[outcome.run_id]
        run.status = "COMPLETED"
        run.input_tokens = 3
        run.output_tokens = 5
        assistant = session.messages[run.assistant_message_id]
        assistant.content = "答案内容[S1]。"
        assistant.status = "COMPLETED"
        assistant.finish_reason = "NORMAL"
        return run

    async def test_replay_returns_data_without_new_rows(self):
        session = FakeSession()
        run = await self._completed_run(session)
        before = len(session.messages)
        service = _service(session)
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        assert outcome.run_id == run.id
        assert outcome.replay is not None
        assert outcome.replay.content == "答案内容[S1]。"
        assert outcome.replay.finish_reason == "normal"
        assert outcome.replay.tokens == 8
        assert len(session.messages) == before  # 不新增消息
        assert len(session.answer_runs) == 1  # 不新增 run

    async def test_hash_mismatch_reused(self):
        session = FakeSession()
        await self._completed_run(session)
        service = _service(session)
        with pytest.raises(IdempotencyKeyReusedError):
            await service.accept(USER, SESSION, "另一个问题", KEY, _hash(SESSION, "另一个问题"))

    async def test_active_run_in_progress(self):
        session = FakeSession()
        await self._completed_run(session)
        # 置为活跃
        run = next(iter(session.answer_runs.values()))
        run.status = "GENERATING"
        service = _service(session)
        with pytest.raises(RequestInProgressError) as exc:
            await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        assert exc.value.details["run_id"] == run.id

    async def test_terminal_failed_rejected(self):
        session = FakeSession()
        run = await self._completed_run(session)
        run.status = "FAILED"
        service = _service(session)
        with pytest.raises(IdempotentRequestTerminalError):
            await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))

    async def test_session_busy_with_other_key(self):
        session = FakeSession()
        _seed(session)
        service = _service(session)
        await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        other_key = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        with pytest.raises(SessionBusyError):
            await service.accept(USER, SESSION, "q2", other_key, _hash(SESSION, "q2"))


class TestStaleRecovery:
    async def test_stale_run_recovered_then_accept(self):
        session = FakeSession()
        _seed(session)
        service = _service(session)
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        run = session.answer_runs[outcome.run_id]
        run.status = "GENERATING"
        run.started_at = utc_now() - timedelta(seconds=1000)
        assistant = session.messages[run.assistant_message_id]
        assistant.status = "STREAMING"
        # 新请求（不同 key）：stale 恢复后成功
        other_key = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        outcome2 = await service.accept(
            USER, SESSION, "新问题", other_key, _hash(SESSION, "新问题")
        )
        assert run.status == "FAILED"
        assert run.error_code == "STALE_RUN_RECOVERED"
        assert assistant.status == "FAILED"
        assert assistant.finish_reason == "ERROR"
        assert session.answer_runs[outcome2.run_id].status == "ACCEPTED"

    async def test_fresh_active_run_never_recovered(self):
        session = FakeSession()
        _seed(session)
        service = _service(session)
        outcome = await service.accept(USER, SESSION, "q", KEY, _hash(SESSION, "q"))
        run = session.answer_runs[outcome.run_id]
        run.status = "GENERATING"
        other_key = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
        with pytest.raises(SessionBusyError):
            await service.accept(USER, SESSION, "q2", other_key, _hash(SESSION, "q2"))
        assert run.status == "GENERATING"  # 未超过阈值，不被回收


class TestHash:
    def test_request_hash_stable_and_scoped(self):
        h1 = AnswerService.request_hash_of("s1", " 问题  ")
        h2 = AnswerService.request_hash_of("s1", "问题")
        assert h1 == h2
        assert len(h1) == 64
        assert AnswerService.request_hash_of("s1", "问题") != AnswerService.request_hash_of(
            "s2", "问题"
        )
        assert AnswerService.request_hash_of("s1", "问题") != AnswerService.request_hash_of(
            "s1", "其他"
        )
