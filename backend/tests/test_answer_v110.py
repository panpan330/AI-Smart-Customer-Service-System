"""v1.1 answer integration: intent detection + follow-up suggestions via aux."""


from app.ai.rag.orchestrator import RAGOrchestrator
from app.ai.retrieval.models import Candidate
from app.core.config import Settings
from app.services.answer_service import AnswerService
from tests.fake_answer_session import FakeSession
from tests.test_answer_accept import KEY, SESSION, USER, FakeFactory, _hash, _seed
from tests.test_answer_stream import FakeQwen, FakeRetriever, _candidate


def _settings(**kw) -> Settings:
    base = dict(
        answer_run_stale_seconds=180,
        qwen_read_timeout_seconds=90,
        rag_dense_min_score=0.35,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


class _Result:
    def __init__(self, content: str) -> None:
        self.content = content


class FakeAux:
    """Aux provider: intent+rewrite for run_id 'intent', suggestions otherwise."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def complete(self, messages, *, run_id, max_output_tokens, temperature):
        self.calls.append(run_id)
        if run_id == "intent":
            return _Result(
                '{"intent": "after_sales", "rewritten_question": "型号 X100 保修多久？"}'
            )
        return _Result(
            '{"suggestions": ["延保多少钱一年？", "保修期内修要花钱吗？", "在哪申请售后？"]}'
        )


class FakeAuxFailing:
    async def complete(self, messages, *, run_id, max_output_tokens, temperature):
        raise RuntimeError("aux down")


def _service(
    session: FakeSession,
    *,
    aux,
    qwen: FakeQwen | None = None,
    candidates: list[Candidate] | None = None,
) -> AnswerService:
    settings = _settings()
    retriever = FakeRetriever(candidates)
    orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
        retriever=retriever,  # type: ignore[arg-type]
        qwen_provider=qwen or FakeQwen(),
        settings=settings,
    )
    return AnswerService(  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
        settings=settings,
        orchestrator=orchestrator,
        aux_provider=aux,
    )


async def _accept(
    session: FakeSession, service: AnswerService, question: str = "保修期多久"
) -> str:
    outcome = await service.accept(USER, SESSION, question, KEY, _hash(SESSION, question))
    assert outcome.replay is None
    return outcome.run_id


def _events(service: AnswerService, run_id: str):
    async def _is_disconnected() -> bool:
        return False

    return service.stream_answer(
        USER,
        run_id,
        request_id="req-1",
        is_disconnected=_is_disconnected,
    )


class TestIntentAndSuggestions:
    async def test_normal_answer_persists_intent_and_suggestions(self):
        session = FakeSession()
        _seed(session)
        aux = FakeAux()
        service = _service(
            session,
            aux=aux,
            candidates=[
                _candidate(
                    "c1",
                    "型号 X100 的保修期为二十四个月，即 24 个月。延保服务每延长一年收费 199 元。",
                )
            ],
        )
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        # intent 事件 + suggestions ready
        assert "intent" in kinds
        intent_event = next(e for e in events if e.event == "intent")
        assert intent_event.data == {"intent": "after_sales"}
        suggestion_event = next(e for e in events if e.event == "suggestions")
        assert suggestion_event.data["status"] == "ready"
        assert len(suggestion_event.data["items"]) == 3
        assert "delta" in kinds and "done" in kinds

        run = session.answer_runs[run_id]
        # 意图持久化到用户消息
        user_message = session.messages[run.user_message_id]
        assert user_message.intent_code == "after_sales"
        # 建议持久化
        assistant_id = run.assistant_message_id
        persisted = [s for s in session.suggestions if s.assistant_message_id == assistant_id]
        assert len(persisted) == 3
        assert [s.position for s in persisted] == [1, 2, 3]
        assert aux.calls == ["intent", "suggestions"]

    async def test_suggestion_failure_keeps_answer_status(self):
        session = FakeSession()
        _seed(session)
        service = _service(
            session,
            aux=FakeAuxFailing(),
            candidates=[
                _candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。")
            ],
        )
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        assert "done" in kinds
        done_event = next(e for e in events if e.event == "done")
        assert done_event.data == {"status": "completed", "reason": "normal"}
        suggestion_event = next(e for e in events if e.event == "suggestions")
        assert suggestion_event.data == {"status": "skipped", "items": []}
        # 建议失败：发 warning 事件，但不改变主回答成功状态
        assert "warning" in kinds
        run = session.answer_runs[run_id]
        assert run.status == "COMPLETED"
        # 建议失败不改主回答成功状态，无建议持久化
        assert all(
            s.assistant_message_id != run.assistant_message_id
            for s in session.suggestions
        )

    async def test_fallback_no_evidence_only_intent(self):
        session = FakeSession()
        _seed(session)
        service = _service(session, aux=FakeAux(), candidates=[])
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        # 无证据 → 固定兜底：仍识别意图（intent 事件），但不生成建议
        assert "intent" in kinds
        assert "sources" in kinds
        suggestion_event = next(e for e in events if e.event == "suggestions")
        assert suggestion_event.data == {"status": "skipped", "items": []}
        done_event = next(e for e in events if e.event == "done")
        assert done_event.data["status"] == "fallback"
        assert all(
            s.assistant_message_id != session.answer_runs[run_id].assistant_message_id
            for s in session.suggestions
        )

    async def test_replay_reads_persisted_suggestions_without_aux(self):
        session = FakeSession()
        _seed(session)
        aux = FakeAux()
        service = _service(
            session,
            aux=aux,
            candidates=[
                _candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。")
            ],
        )
        run_id = await _accept(session, service)
        await _collect(service, run_id)
        aux.calls.clear()
        # 幂等重放：同 key → 重放，读持久化建议，不调用 aux
        outcome = await service.accept(
            USER, SESSION, "保修期多久", KEY, _hash(SESSION, "保修期多久")
        )
        assert outcome.replay is not None
        replay_events = []
        async def _is_disc() -> bool:
            return False

        async for event in service.stream_answer(
            USER, outcome.run_id, request_id="r", is_disconnected=_is_disc
        ):
            replay_events.append(event)
        suggestion_event = next(e for e in replay_events if e.event == "suggestions")
        assert suggestion_event.data["status"] == "ready"
        assert len(suggestion_event.data["items"]) == 3
        assert aux.calls == []
        assert not any(e.event == "intent" for e in replay_events)


async def _collect(service: AnswerService, run_id: str) -> list:
    async def _is_disc() -> bool:
        return False

    events = []
    async for event in service.stream_answer(
        USER, run_id, request_id="r", is_disconnected=_is_disc
    ):
        events.append(event)
    return events
