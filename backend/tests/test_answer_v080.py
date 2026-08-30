"""v0.8 answer integration tests: quota, idempotent no-count, history, rewrite."""

import pytest

from app.ai.providers.qwen import QwenStreamResult
from app.ai.rag.orchestrator import RAGOrchestrator
from app.ai.retrieval.models import Candidate, RetrievalResult
from app.core.config import Settings
from app.core.errors import DailyQuotaExceededError
from app.db.models.user import utc_now
from app.services.answer_service import AnswerService
from app.services.quota_service import QuotaService
from tests.fake_answer_session import FakeSession
from tests.test_answer_accept import (
    KEY as IDEM_KEY,
)
from tests.test_answer_accept import (
    SESSION,
    USER,
    FakeFactory,
    _hash,
    _seed,
)

KB_A = "22222222-2222-4222-8222-222222222222"


def _settings(**kw) -> Settings:
    base = dict(
        answer_run_stale_seconds=180,
        qwen_read_timeout_seconds=90,
        daily_question_limit=100,
        history_max_turns=4,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _candidate(chunk_id: str, content: str) -> Candidate:
    return Candidate(
        chunk_id=chunk_id,
        content=content,
        content_hash=f"hash-{chunk_id}",
        document_id="doc-1",
        knowledge_base_id=KB_A,
        index_version_id="ver-1",
        chunk_index=1,
        document_name="a.txt",
        heading=None,
        dense_score=0.9,
        dense_rank=1,
        bm25_score=None,
        bm25_rank=None,
        rrf_score=0.5,
        fused_rank=1,
        matched_branches=1,
    )


class FakeRetriever:
    def __init__(self, candidates: list[Candidate] | None = None) -> None:
        self.candidates = candidates or []
        self.calls = 0

    async def retrieve(self, knowledge_base_id: str, question: str) -> RetrievalResult:
        self.calls += 1
        return RetrievalResult(
            retrieval_config_version="hybrid-rrf-test",
            index_version_id="ver-1",
            knowledge_base_id=knowledge_base_id,
            dense_hit_count=len(self.candidates),
            bm25_hit_count=0,
            union_count=len(self.candidates),
            deduplicated_count=len(self.candidates),
            candidates=tuple(self.candidates),
            dropped=(),
            timing_ms={"total_ms": 1},
            usage={},
        )


class CapturingQwen:
    """Captures the message list it receives so history can be asserted."""

    def __init__(self, deltas: list[str] | None = None) -> None:
        self.deltas = deltas or ["型号 X100 保修 24 个月[S1]。"]
        self.calls = 0
        self.messages: list[dict] = []

    async def stream_chat(self, messages, *, run_id, result_holder):
        self.calls += 1
        self.messages.append(messages)
        for delta in self.deltas:
            yield delta
        result_holder.append(
            QwenStreamResult(
                content="".join(self.deltas),
                input_tokens=5,
                output_tokens=5,
                finish_reason="stop",
                first_token_latency_ms=100,
                total_latency_ms=500,
            )
        )


class FakeAuxProvider:
    def __init__(self, result="型号 X100 的保修期是多久"):
        self.result = result
        self.calls = 0

    async def complete(self, messages, *, run_id, max_output_tokens, temperature):
        self.calls += 1
        from app.ai.providers.qwen import QwenStreamResult

        return QwenStreamResult(
            content=self.result,
            input_tokens=1,
            output_tokens=1,
            finish_reason="stop",
            first_token_latency_ms=None,
            total_latency_ms=1,
        )


def _service(
    session: FakeSession,
    *,
    qwen: CapturingQwen | None = None,
    candidates: list[Candidate] | None = None,
    settings: Settings | None = None,
    aux_provider: FakeAuxProvider | None = None,
) -> AnswerService:
    settings = settings or _settings()
    retriever = FakeRetriever(candidates)
    orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
        retriever=retriever,  # type: ignore[arg-type]
        qwen_provider=qwen or CapturingQwen(),  # type: ignore[arg-type]
        settings=settings,
    )
    return AnswerService(  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
        settings=settings,
        orchestrator=orchestrator,
        aux_provider=aux_provider,  # type: ignore[arg-type]
    )


async def _accept_async(
    session: FakeSession, service: AnswerService, question: str
) -> str:
    outcome = await service.accept(
        USER, SESSION, question, IDEM_KEY, _hash(SESSION, question)
    )
    assert outcome.replay is None
    return outcome.run_id


async def _seed_history(session: FakeSession, user_seq: int, ass_seq: int) -> None:
    from app.db.models.message import Message
    from app.db.models.user import utc_now

    session.messages[f"u-{user_seq}"] = Message(
        id=f"u-{user_seq}",
        session_id=SESSION,
        sequence_no=user_seq,
        role="USER",
        content="型号 X100 保修多久？",
        status="COMPLETED",
        intent_code=None,
        finish_reason=None,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.messages[f"a-{ass_seq}"] = Message(
        id=f"a-{ass_seq}",
        session_id=SESSION,
        sequence_no=ass_seq,
        role="ASSISTANT",
        content="型号 X100 保修 24 个月。",
        status="COMPLETED",
        intent_code=None,
        finish_reason=None,
        created_at=utc_now(),
        updated_at=utc_now(),
    )


class TestQuotaIntegration:
    async def test_idempotent_replay_does_not_consume(self):
        session = FakeSession()
        _seed(session)
        service = _service(session, candidates=[_candidate("c1", "型号 X100 保修 24 个月。")])
        run = await _accept_async(session, service, "保修期多久")
        # 先让 run 到达终态 COMPLETED，才可重放
        events = [e async for e in _stream(service, run)]
        assert any(e.event == "done" for e in events)
        date = QuotaService.usage_date_of(utc_now())
        assert session.counters[(USER, date)].question_count == 1
        # 同键重放：返回 replay，不新增消费
        outcome = await service.accept(
            USER, SESSION, "保修期多久", IDEM_KEY, _hash(SESSION, "保修期多久")
        )
        assert outcome.replay is not None
        assert session.counters[(USER, date)].question_count == 1

    async def test_accept_exceeding_limit_raises_429(self):
        session = FakeSession()
        _seed(session)
        settings = _settings(daily_question_limit=1)
        service = _service(session, settings=settings)
        run = await _accept_async(session, service, "问题1")
        # 先让第一次 run 到达终态，释放会话占用
        await _drain(service, run)
        # 换新幂等键再提问：命中配额限制
        with pytest.raises(DailyQuotaExceededError) as exc:
            await service.accept(
                USER,
                SESSION,
                "问题2",
                "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                _hash(SESSION, "问题2"),
            )
        assert exc.value.status_code == 429
        assert exc.value.code == "DAILY_QUOTA_EXCEEDED"

    async def test_history_is_sent_to_generation(self):
        session = FakeSession()
        _seed(session)
        await _seed_history(session, 1, 2)
        qwen = CapturingQwen()
        service = _service(
            session,
            qwen=qwen,
            candidates=[_candidate("c1", "型号 X100 保修 24 个月。")],
        )
        run = await _accept_async(session, service, "那它保修多久")
        events = [e async for e in _stream(service, run)]
        assert any(e.event == "done" for e in events)
        # 检查发给模型的 user prompt 包含历史
        user_msg = qwen.messages[0][1]["content"]
        assert "<conversation_history>" in user_msg
        assert "用户：型号 X100 保修多久？" in user_msg


def _stream(service: AnswerService, run_id: str):
    async def _disc() -> bool:
        return False

    async def _gen():
        async for event in service.stream_answer(
            USER, run_id, request_id="req-1", is_disconnected=_disc
        ):
            yield event

    return _gen()


async def _drain(service: AnswerService, run_id: str) -> None:
    async for _ in _stream(service, run_id):
        pass
