"""v1.2 answer integration: automatic KB routing + joint retrieval + fallback."""


from app.ai.rag.orchestrator import RAGOrchestrator
from app.core.config import Settings
from app.services.answer_service import AnswerService
from tests.fake_answer_session import FakeSession
from tests.test_answer_accept import (
    KB_A,
    KB_B,
    SESSION,
    USER,
    FakeFactory,
    _hash,
    _seed,
)
from tests.test_answer_stream import FakeQwen, FakeRetriever, _candidate


def _settings(**kw) -> Settings:
    base = dict(
        answer_run_stale_seconds=180,
        qwen_read_timeout_seconds=90,
        rag_dense_min_score=0.35,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _service(
    session: FakeSession,
    *,
    qwen: FakeQwen | None = None,
    candidates: list | None = None,
) -> AnswerService:
    settings = _settings()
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


async def _accept(session, service, question):
    out = await service.accept(USER, SESSION, question, "k" * 36, _hash(SESSION, question))
    return out.run_id


def _events(service, run_id):
    async def _is_disc() -> bool:
        return False

    return service.stream_answer(USER, run_id, request_id="req", is_disconnected=_is_disc)


def _two_kb_session():
    session = FakeSession()
    _seed(session, kb_ids=[KB_A, KB_B])
    session.knowledge_bases[KB_A].routing_keywords = ["保修"]
    session.knowledge_bases[KB_B].routing_keywords = ["退货"]
    return session


class TestAutoRoute:
    async def test_high_confidence_routes_single_with_evidence(self):
        session = _two_kb_session()
        # 首选库有证据（候选内容与 query 词法一致）→ 单库
        service = _service(
            session,
            candidates=[
                _candidate(
                    "c1",
                    "型号 X100 的保修期为二十四个月，即 24 个月。延保服务每延长一年收费 199 元。",
                )
            ],
        )
        run_id = await _accept(session, service, "X100 保修多久")
        events = [e async for e in _events(service, run_id)]
        route = next(e for e in events if e.event == "route")
        assert route.data["strategy"] == "single"
        assert route.data["knowledge_bases"][0]["id"] == KB_A
        run = session.answer_runs[run_id]
        assert run.routed_knowledge_base_ids == [KB_A]
        assert run.status == "COMPLETED"

    async def test_cross_domain_routes_two(self):
        session = _two_kb_session()
        service = _service(
            session,
            candidates=[
                _candidate("c1", "型号 X100 保修期二十四个月。"),
                _candidate("c2", "七天无理由退货。"),
            ],
        )
        run_id = await _accept(session, service, "保修和退货分别怎么规定")
        events = [e async for e in _events(service, run_id)]
        route = next(e for e in events if e.event == "route")
        assert route.data["strategy"] == "auto"
        assert len(route.data["knowledge_bases"]) == 2
        run = session.answer_runs[run_id]
        assert set(run.routed_knowledge_base_ids or []) == {KB_A, KB_B}

    async def test_primary_no_evidence_extends_to_second(self):
        session = _two_kb_session()
        # 首选库 A 无证据（候选为空）→ 受限扩展到第二库 B
        service = _service(session, candidates=[])
        run_id = await _accept(session, service, "X100 保修多久")
        events = [e async for e in _events(service, run_id)]
        route = next(e for e in events if e.event == "route")
        assert len(route.data["knowledge_bases"]) == 2
        run = session.answer_runs[run_id]
        assert set(run.routed_knowledge_base_ids or []) == {KB_A, KB_B}
        assert run.status == "FALLBACK"
