"""Answer stream execution tests (v0.7 §5/§9): state machine and SSE events."""

import asyncio

from app.ai.providers.qwen import QwenProviderError, QwenStreamResult
from app.ai.rag.orchestrator import RAGOrchestrator
from app.ai.retrieval.models import Candidate, RetrievalResult
from app.core.config import Settings
from app.services.answer_service import FALLBACK_TEXT, AnswerService
from tests.fake_answer_session import FakeSession
from tests.test_answer_accept import (
    KEY,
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
        rag_dense_min_score=0.35,
        rag_lexical_anchor_coverage=0.4,
        final_evidence_top_k=6,
        final_evidence_per_document=3,
        rag_sentence_buffer_max_chars=600,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _candidate(chunk_id: str, content: str, dense_score: float = 0.9) -> Candidate:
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
        dense_score=dense_score,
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
        return self._result(knowledge_base_id)

    async def retrieve_many(
        self, knowledge_base_ids, query: str, *, query_vector=None
    ) -> RetrievalResult:
        self.calls += 1
        ids = list(knowledge_base_ids)
        return self._result(ids[0] if ids else "none")

    async def embed_query(self, text: str):
        class _Embed:
            vectors = [[0.1] * 8]
            usage = {}
        return _Embed()

    async def probe_dense(self, knowledge_base_ids, query_vector, *, per_kb=5) -> dict[str, float]:
        return {kb_id: 0.9 for kb_id in knowledge_base_ids}

    def _result(self, knowledge_base_id: str) -> RetrievalResult:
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


class FakeQwen:
    def __init__(self, deltas: list[str] | None = None, error=None) -> None:
        self.deltas = deltas or ["型号 X100 的保修期为 24 个月[S1]。", "延保一年收费 199 元[S1]。"]
        self.error = error
        self.calls = 0

    async def stream_chat(self, messages, *, run_id, result_holder):
        self.calls += 1
        if self.error is not None:
            raise self.error
        for delta in self.deltas:
            yield delta
        result_holder.append(
            QwenStreamResult(
                content="".join(self.deltas),
                input_tokens=5,
                output_tokens=3,
                finish_reason="stop",
                first_token_latency_ms=120,
                total_latency_ms=500,
            )
        )


def _service(
    session: FakeSession,
    qwen: FakeQwen | None = None,
    candidates: list[Candidate] | None = None,
    settings: Settings | None = None,
) -> AnswerService:
    settings = settings or _settings()
    retriever = FakeRetriever(candidates)
    orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
        retriever=retriever,  # type: ignore[arg-type]
        qwen_provider=qwen or FakeQwen(),  # type: ignore[arg-type]
        settings=settings,
    )
    return AnswerService(  # type: ignore[arg-type]
        session_factory=FakeFactory(session),  # type: ignore[arg-type]
        settings=settings,
        orchestrator=orchestrator,
    )


async def _accept(
    session: FakeSession, service: AnswerService, question: str = "保修期多久"
) -> str:
    outcome = await service.accept(USER, SESSION, question, KEY, _hash(SESSION, question))
    assert outcome.replay is None
    return outcome.run_id


def _events(service: AnswerService, run_id: str, *, disconnected: bool = False):
    async def _is_disconnected() -> bool:
        return disconnected

    async def _stream():
        async for event in service.stream_answer(
            USER,
            run_id,
            request_id="req-1",
            is_disconnected=_is_disconnected,
        ):
            yield event

    return _stream()


class TestNormalFlow:
    async def test_event_sequence_and_state(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen()
        service = _service(
            session,
            qwen=qwen,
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
        assert kinds == [
            "meta", "status", "route", "status", "delta", "delta", "guard",
            "sources", "suggestions", "usage", "done",
        ]
        assert events[0].data["run_id"] == run_id
        assert events[0].data["replayed"] is False
        assert events[0].data["quota"]["limit"] == 100
        assert events[0].data["quota"]["used"] == 1
        assert events[0].data["quota"]["remaining"] == 99
        assert events[1].data == {"status": "retrieving"}
        assert events[2].data["strategy"] == "single"
        assert events[2].data["knowledge_bases"][0]["name"] == "2222"
        assert events[3].data == {"status": "generating"}
        assert events[4].data["content"] == "型号 X100 的保修期为 24 个月[S1]。"
        assert events[5].data["content"] == "延保一年收费 199 元[S1]。"
        assert events[6].event == "guard"
        assert events[-1].data == {"status": "completed", "reason": "normal"}
        assert events[-2].data == {"tokens": 8, "quota_remaining": 99}
        # 事件 ID 严格递增
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        # 终态
        run = session.answer_runs[run_id]
        assert run.status == "COMPLETED"
        assert run.output_tokens == 3
        assert run.total_latency_ms == 500
        assistant = session.messages[run.assistant_message_id]
        assert assistant.status == "COMPLETED"
        assert assistant.finish_reason == "NORMAL"
        assert assistant.content == "型号 X100 的保修期为 24 个月[S1]。延保一年收费 199 元[S1]。"
        # 引用只建实际使用的
        assert len(session.citations) == 1
        assert session.citations[0].citation_key == "S1"
        assert session.citations[0].snippet_snapshot
        # retrieval 行：SELECTED → USED
        assert all(r.decision == "USED" for r in session.retrieval_rows)
        # 单终止事件
        assert kinds.count("done") == 1
        assert "error" not in kinds

    async def test_multi_source_citations(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen(deltas=["保修 24 个月[S1] 且含糖 10 克[S2]。"])
        candidates = [
            _candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。"),
            _candidate("c2", "每 100 毫升苹果汁含糖量约为 10 克。", dense_score=0.8),
        ]
        service = _service(session, qwen=qwen, candidates=candidates)
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        assert events[-1].data == {"status": "completed", "reason": "normal"}
        sources = next(e for e in events if e.event == "sources")
        assert [i["source_no"] for i in sources.data["items"]] == [1, 2]
        assert len(session.citations) == 2


class TestFallback:
    async def test_no_evidence_uses_fallback_without_qwen(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen()
        service = _service(session, qwen=qwen, candidates=[])
        run_id = await _accept(session, service, question="完全无关的问题")
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        assert kinds == [
            "meta", "status", "route", "delta", "sources",
            "suggestions", "usage", "done",
        ]
        assert qwen.calls == 0  # 兜底不调用 Qwen
        delta = next(e for e in events if e.event == "delta")
        assert delta.data["content"] == FALLBACK_TEXT
        assert events[-1].data == {"status": "fallback", "reason": "no_evidence"}
        usage = next(e for e in events if e.event == "usage")
        assert usage.data == {"tokens": 0, "quota_remaining": 99}
        run = session.answer_runs[run_id]
        assert run.status == "FALLBACK"
        assistant = session.messages[run.assistant_message_id]
        assert assistant.finish_reason == "FALLBACK"

    async def test_zero_kb_fallback(self):
        session = FakeSession()
        _seed(session, kb_ids=[])
        qwen = FakeQwen()
        service = _service(session, qwen=qwen)
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        assert qwen.calls == 0
        assert events[-1].data == {"status": "fallback", "reason": "no_evidence"}


class TestErrors:
    async def test_qwen_error_emits_single_error_and_fails_run(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen(error=QwenProviderError("LLM_RATE_LIMITED", "限流", retryable=True))
        service = _service(session, qwen=qwen, candidates=[_candidate("c1", "证据内容")])
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        assert kinds[-1] == "error"
        assert "done" not in kinds
        assert "sources" not in kinds
        error = events[-1].data
        assert error["run_id"] == run_id
        assert error["phase"] == "generating"
        assert error["error"]["code"] == "LLM_RATE_LIMITED"
        assert error["error"]["retryable"] is True
        run = session.answer_runs[run_id]
        assert run.status == "FAILED"
        assert run.error_code == "LLM_RATE_LIMITED"
        assistant = session.messages[run.assistant_message_id]
        assert assistant.status == "FAILED"
        assert assistant.finish_reason == "ERROR"

    async def test_citation_failure_fails_run(self):
        session = FakeSession()
        _seed(session)
        # 模型输出无引用 → 校验失败
        qwen = FakeQwen(deltas=["没有任何引用的句子。"])
        service = _service(session, qwen=qwen, candidates=[_candidate("c1", "证据内容")])
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        assert events[-1].event == "error"
        assert events[-1].data["error"]["code"] == "CITATION_VALIDATION_FAILED"
        run = session.answer_runs[run_id]
        assert run.status == "FAILED"
        assert run.error_code == "CITATION_VALIDATION_FAILED"


class TestReplay:
    async def test_replay_does_not_retrieve_or_call_qwen(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen()
        service = _service(
            session,
            qwen=qwen,
            candidates=[
                _candidate(
                    "c1",
                    "型号 X100 的保修期为二十四个月，即 24 个月。延保服务每延长一年收费 199 元。",
                )
            ],
        )
        run_id = await _accept(session, service)
        # 先跑完一次（正常流）
        events = [e async for e in _events(service, run_id)]
        assert events[-1].data == {"status": "completed", "reason": "normal"}
        # 同键重放：通过 accept 拿到 replay
        outcome = await service.accept(
            USER, SESSION, "保修期多久", KEY, _hash(SESSION, "保修期多久")
        )
        assert outcome.replay is not None
        # 重放流：不检索、不调用模型
        qwen.calls = 0
        service._orchestrator._retriever.calls = 0  # type: ignore[attr-defined]
        replay_events = [e async for e in _events(service, outcome.run_id)]
        kinds = [e.event for e in replay_events]
        assert kinds == ["meta", "route", "delta", "sources", "suggestions", "usage", "done"]
        assert replay_events[0].data["replayed"] is True
        assert "status" not in kinds  # 不发 retrieving/generating
        assert qwen.calls == 0
        assert service._orchestrator._retriever.calls == 0  # type: ignore[attr-defined]
        assert (
            replay_events[2].data["content"]
            == "型号 X100 的保修期为 24 个月[S1]。延保一年收费 199 元[S1]。"
        )
        # 不新增消息/run
        assert len(session.messages) == 2
        assert len(session.answer_runs) == 1


class TestDisconnect:
    async def test_disconnect_cancels_run_keeping_partial(self):
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen(
            deltas=["已通过校验的第一句 24 个月[S1]。", "第二句延保 199 元[S1]。"]
        )
        service = _service(
            session,
            qwen=qwen,
            candidates=[
                _candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。延保 199 元。"),
            ],
        )

        class FlakyQwen:
            def __init__(self, inner: FakeQwen) -> None:
                self._inner = inner
                self._first = True

            async def stream_chat(self, messages, *, run_id, result_holder):
                async for delta in self._inner.stream_chat(
                    messages, run_id=run_id, result_holder=result_holder
                ):
                    if self._first:
                        self._first = False
                        yield delta
                        break  # 模拟第一个 delta 后断连

        service._orchestrator._qwen = FlakyQwen(qwen)  # type: ignore[attr-defined]
        run_id = await _accept(session, service)

        async def _stream_with_disconnect():
            async def _not_disconnected() -> bool:
                return False

            async for event in service.stream_answer(
                USER, run_id, request_id="req-1", is_disconnected=_not_disconnected
            ):
                yield event

        # 手动模拟：第一个 delta 后客户端 abort → 直接关闭 service 生成器
        async def _not_disconnected() -> bool:
            return False

        gen = service.stream_answer(
            USER, run_id, request_id="req-1", is_disconnected=_not_disconnected
        )
        events = []
        async for event in gen:
            events.append(event)
            if event.event == "delta":
                break
        await gen.aclose()
        # 断连后终态持久化（shield 完成）
        run = session.answer_runs[run_id]
        assert run.status == "CANCELLED"
        assistant = session.messages[run.assistant_message_id]
        assert assistant.status == "CANCELLED"
        assert assistant.finish_reason == "CLIENT_DISCONNECTED"
        assert assistant.content == "已通过校验的第一句 24 个月[S1]。"  # 保留已通过校验部分


class TestHeartbeat:
    async def test_ping_emitted_during_slow_model_without_cancel(self):

        session = FakeSession()
        _seed(session)
        qwen = FakeQwen(deltas=["保修 24 个月[S1]。"])
        service = _service(
            session,
            qwen=qwen,
            candidates=[_candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。")],
            settings=_settings(sse_heartbeat_seconds=0.05),
        )

        class SlowFirstQwen(FakeQwen):
            async def stream_chat(self, messages, *, run_id, result_holder):
                await asyncio.sleep(0.2)  # 第一个 delta 前慢于心跳间隔
                async for delta in self._inner_deltas():
                    yield delta
                result_holder.append(
                    QwenStreamResult(
                        content="".join(self.deltas),
                        input_tokens=1,
                        output_tokens=1,
                        finish_reason="stop",
                        first_token_latency_ms=200,
                        total_latency_ms=250,
                    )
                )

            async def _inner_deltas(self):
                for delta in self.deltas:
                    yield delta

        service._orchestrator._qwen = SlowFirstQwen()  # type: ignore[attr-defined]
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        assert "ping" in kinds  # 慢调用期间心跳已发
        assert kinds[-1] == "done"  # 上游未被取消，正常完成
        run = session.answer_runs[run_id]
        assert run.status == "COMPLETED"
        assert kinds.count("done") == 1


class TestVerificationFailure:
    async def test_unsupported_citation_never_turns_into_delta(self):
        """任何未被证据支持的引用都必须被拦截，绝不能进入 delta。

        The SentenceBuffer drops a sentence citing an unknown [S#] (never sends
        it); the rest of the answer continues. No "partial answer + fallback"
        corruption and no unauthorized citation reaches the client.
        """
        session = FakeSession()
        _seed(session)
        qwen = FakeQwen(deltas=["引用不存在的 [S9]。", "型号 X100 保修 24 个月[S1]。"])
        service = _service(session, qwen=qwen, candidates=[
            _candidate("c1", "型号 X100 的保修期为 24 个月。", dense_score=0.9),
        ])
        run_id = await _accept(session, service)
        events = [e async for e in _events(service, run_id)]
        kinds = [e.event for e in events]
        # 无依据引用句段未进入 delta
        assert all(
            "引用不存在的" not in (e.data.get("content") or "")
            for e in events if e.event == "delta"
        )
        # 剩余合法句段正常发出，run 正常完成，未追加完整兜底
        assert any(
            "保修 24 个月" in (e.data.get("content") or "")
            for e in events if e.event == "delta"
        )
        assert "done" in kinds
        done = next(e for e in events if e.event == "done")
        assert done.data["status"] == "completed"
        run = session.answer_runs[run_id]
        assert run.status == "COMPLETED"
