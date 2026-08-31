"""Answer stream API tests (v0.7 §9): SSE contract over TestClient with fakes."""

import json
import uuid

from fastapi.testclient import TestClient

from app.ai.rag.orchestrator import RAGOrchestrator
from app.ai.retrieval.models import Candidate
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.main import create_app
from app.services.answer_service import AnswerService
from tests.fake_answer_session import FakeSession
from tests.test_answer_stream import FakeQwen, FakeRetriever

KB_A = "22222222-2222-4222-8222-222222222222"
KB_B = "33333333-3333-4333-8333-333333333333"
PASSWORD = "Test-pass-12345"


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


class SessionProvider:
    def __init__(self, session: FakeSession) -> None:
        self.session = session

    async def __call__(self):
        yield self.session


def _settings(**kw) -> Settings:
    base = dict(
        app_version="1.7.0",
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
        rag_dense_min_score=0.35,
        rag_lexical_anchor_coverage=0.4,
        final_evidence_top_k=6,
        final_evidence_per_document=3,
        rag_sentence_buffer_max_chars=600,
        answer_run_stale_seconds=180,
        qwen_read_timeout_seconds=90,
        max_question_length=500,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def _client(monkeypatch, session: FakeSession, qwen=None, candidates=None):
    app = create_app()
    provider = SessionProvider(session)
    app.dependency_overrides[get_settings] = lambda: _settings()
    app.dependency_overrides[get_session] = provider

    import app.api.routers.answers as answers_module

    class _Factory:
        def __init__(self, session) -> None:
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

    def _fake_factory(settings):
        return _Factory(session)

    monkeypatch.setattr(answers_module, "get_session_factory", _fake_factory)

    def _build_service(factory, settings):
        retriever = FakeRetriever(
            candidates if candidates is not None else [
                _candidate("c1", "型号 X100 的保修期为二十四个月，即 24 个月。")
            ]
        )
        orchestrator = RAGOrchestrator(  # type: ignore[arg-type]
            retriever=retriever,  # type: ignore[arg-type]
            qwen_provider=qwen or FakeQwen(),  # type: ignore[arg-type]
            settings=settings,
        )
        return AnswerService(factory, settings, orchestrator)  # type: ignore[arg-type]

    monkeypatch.setattr(answers_module, "_build_service", _build_service)
    return TestClient(app, raise_server_exceptions=False), provider


def _register(client: TestClient, session: FakeSession) -> tuple[str, str]:
    email = f"v07-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD}
    )
    assert res.status_code == 201, res.text
    body = res.json()["data"]
    return body["access_token"], body["user"]["id"]


def _seed_kb(session: FakeSession, kb_ids: list[str]) -> None:
    from app.db.models.document import Document
    from app.db.models.knowledge_base import KnowledgeBase

    for kb_id in kb_ids:
        session.knowledge_bases[kb_id] = KnowledgeBase(
            id=kb_id, name=kb_id[:4], description="d", routing_keywords=[], status="ACTIVE"
        )
        session.documents[f"doc-{kb_id}"] = Document(
            id=f"doc-{kb_id}",
            knowledge_base_id=kb_id,
            uploaded_by="00000000-0000-0000-0000-000000000000",
            original_name="a.txt",
            file_extension=".txt",
            mime_type="text/plain",
            file_size=4,
            storage_key="k",
            content_hash="h" * 64,
            status="READY",
            chunk_count=1,
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _key() -> str:
    return str(uuid.uuid4())


class TestPreflightErrors:
    def test_missing_idempotency_key_422(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "保修期多久"},
            headers=_auth(token),
        )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_invalid_idempotency_key_422(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "保修期多久"},
            headers={**_auth(token), "Idempotency-Key": "not-a-uuid"},
        )
        assert res.status_code == 422

    def test_blank_question_422(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "   "},
            headers={**_auth(token), "Idempotency-Key": _key()},
        )
        assert res.status_code == 422

    def test_multiple_kbs_auto_route(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A, KB_B])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "保修期多久"},
            headers={**_auth(token), "Idempotency-Key": _key()},
        )
        # v1.2 自动路由：多库不再返回 409 KNOWLEDGE_BASE_SELECTION_REQUIRED，
        # 而是接受请求并进入流式（可能路由到一个或多个库，无证据则兜底）。
        assert res.status_code == 200
        # 已创建 user/assistant 消息与 run
        assert len(session.messages) >= 2
        assert len(session.answer_runs) >= 1


class TestSseFlow:
    def test_normal_stream_headers_and_events(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "X100 保修期多久"},
            headers={**_auth(token), "Idempotency-Key": _key()},
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        assert res.headers["cache-control"] == "no-cache, no-transform"
        assert res.headers["x-request-id"]
        # 解析 SSE 帧
        events = _parse_sse(res.text)
        assert [e["event"] for e in events] == [
            "meta", "status", "route", "status", "delta",
            "guard", "sources", "suggestions", "usage", "done",
        ]
        meta = events[0]
        assert meta["data"]["replayed"] is False
        assert meta["data"]["quota"]["limit"] == 100
        assert meta["data"]["quota"]["used"] == 1
        assert meta["data"]["quota"]["remaining"] == 99
        assert meta["id"].startswith(meta["data"]["run_id"] + ":1")
        assert events[-1]["data"] == {"status": "completed", "reason": "normal"}
        # 第二次请求（新幂等键）仍可正常处理
        res2 = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "另一个问题"},
            headers={**_auth(token), "Idempotency-Key": _key()},
        )
        assert res2.status_code == 200

    def test_replay_events(self, monkeypatch):
        session = FakeSession()
        client, provider = _client(monkeypatch, session)
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        key = _key()
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "X100 保修期多久"},
            headers={**_auth(token), "Idempotency-Key": key},
        )
        assert res.status_code == 200
        events = _parse_sse(res.text)
        assert events[-1]["event"] == "done"
        # 同键同问题重放
        res2 = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "X100 保修期多久"},
            headers={**_auth(token), "Idempotency-Key": key},
        )
        assert res2.status_code == 200
        events2 = _parse_sse(res2.text)
        assert [e["event"] for e in events2] == [
            "meta", "route", "delta", "sources", "suggestions", "usage", "done",
        ]
        assert events2[0]["data"]["replayed"] is True
        assert "status" not in [e["event"] for e in events2]

    def test_fallback_stream_without_qwen(self, monkeypatch):
        session = FakeSession()
        qwen = FakeQwen()
        client, provider = _client(monkeypatch, session, qwen=qwen, candidates=[])
        token, user_id = _register(client, session)
        _seed_kb(session, [KB_A])
        s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
        res = client.post(
            f"/api/v1/sessions/{s['id']}/answers/stream",
            json={"question": "完全无关的问题"},
            headers={**_auth(token), "Idempotency-Key": _key()},
        )
        assert res.status_code == 200
        events = _parse_sse(res.text)
        assert [e["event"] for e in events] == [
            "meta", "status", "route", "delta", "sources", "suggestions", "usage", "done",
        ]
        assert qwen.calls == 0
        assert events[-1]["data"] == {"status": "fallback", "reason": "no_evidence"}
        assert events[-2]["data"] == {"tokens": 0, "quota_remaining": 99}


def _parse_sse(text: str) -> list[dict]:
    frames: list[dict] = []
    current: dict = {}
    for line in text.splitlines():
        if line == "":
            if current:
                frames.append(current)
                current = {}
            continue
        if line.startswith("event: "):
            current["event"] = line[len("event: ") :]
        elif line.startswith("id: "):
            current["id"] = line[len("id: ") :]
        elif line.startswith("data: "):
            current["data"] = json.loads(line[len("data: ") :])
    if current:
        frames.append(current)
    return frames
