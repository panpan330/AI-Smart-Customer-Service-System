"""Conversation + feedback API tests via TestClient with the in-memory fake session."""

import asyncio

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.main import create_app
from app.services.conversation_service import ConversationService
from tests.fake_conversation_session import FakeSession

PASSWORD = "ExamplePass123!"


class SessionProvider:
    def __init__(self) -> None:
        self.session = FakeSession()

    async def __call__(self):
        yield self.session


def _settings(**kwargs) -> Settings:
    base = dict(
        app_version="0.3.0",
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
    )
    base.update(kwargs)
    return Settings(**base)


def _client(provider: SessionProvider | None = None, settings: Settings | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings or _settings()
    app.dependency_overrides[get_session] = provider or SessionProvider()
    return TestClient(app, raise_server_exceptions=False)


def _register(client: TestClient, email: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert res.status_code == 201, res.text
    body = res.json()["data"]
    return body["access_token"], body["user"]["id"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _append(
    provider: SessionProvider, user_id: str, session_id: str, **kwargs
) -> None:
    async def _run() -> None:
        service = ConversationService(provider.session)  # type: ignore[arg-type]
        await service.append_message(user_id, session_id, **kwargs)

    asyncio.run(_run())


class TestCreateSessionApi:
    def test_create_default_title_201(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.post("/api/v1/sessions", json={}, headers=_auth(token))
        assert res.status_code == 201
        data = res.json()["data"]
        assert data["title"] == "新对话"
        assert data["status"] == "active"
        assert data["message_count"] == 0
        assert data["last_message_at"] is None
        assert res.json()["request_id"]
        assert res.headers["X-Request-ID"] == res.json()["request_id"]

    def test_create_custom_title_trimmed(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.post(
                "/api/v1/sessions",
                json={"title": "  退换货咨询  "},
                headers=_auth(token),
            )
        assert res.status_code == 201
        assert res.json()["data"]["title"] == "退换货咨询"

    def test_blank_title_422(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.post(
                "/api/v1/sessions", json={"title": "   "}, headers=_auth(token)
            )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"
        assert res.json()["error"]["details"]["fields"][0]["field"] == "body.title"

    def test_title_over_200_422(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.post(
                "/api/v1/sessions",
                json={"title": "字" * 201},
                headers=_auth(token),
            )
        assert res.status_code == 422

    def test_unknown_field_422(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.post(
                "/api/v1/sessions",
                json={"title": "ok", "extra": 1},
                headers=_auth(token),
            )
        assert res.status_code == 422

    def test_unauthorized_401(self):
        with _client() as client:
            res = client.post("/api/v1/sessions", json={})
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "UNAUTHORIZED"


class TestListSessionsApi:
    def _seed(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, user_id = _register(client, "alice@example.com")
            s1 = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
            s2 = client.post(
                "/api/v1/sessions", json={"title": "有消息"}, headers=_auth(token)
            ).json()["data"]
            _append(
                provider,
                user_id,
                s2["id"],
                role="USER",
                content="  你好\n世界  ",
                status="COMPLETED",
            )
            _append(
                provider,
                user_id,
                s2["id"],
                role="ASSISTANT",
                content="回答",
                status="COMPLETED",
                finish_reason="NORMAL",
            )
            return provider, client, token, user_id, s1, s2

    def test_list_envelope_and_order(self):
        provider, client, token, _, s1, s2 = self._seed()
        res = client.get("/api/v1/sessions", headers=_auth(token))
        assert res.status_code == 200
        body = res.json()
        assert body["meta"] == {"page": 1, "page_size": 20, "total": 2, "total_pages": 1}
        items = body["data"]["items"]
        assert [i["id"] for i in items] == [s2["id"], s1["id"]]
        assert items[0]["message_count"] == 2
        assert items[0]["last_message_preview"] == "回答"
        assert items[0]["last_message_at"] is not None
        assert items[1]["message_count"] == 0
        assert items[1]["last_message_preview"] is None
        assert body["request_id"]
        assert res.headers["X-Request-ID"] == body["request_id"]

    def test_status_filter_and_pagination(self):
        provider, client, token, _, s1, s2 = self._seed()
        res = client.get("/api/v1/sessions?status=archived", headers=_auth(token))
        assert res.json()["meta"]["total"] == 0
        res = client.get("/api/v1/sessions?page=1&page_size=1", headers=_auth(token))
        assert len(res.json()["data"]["items"]) == 1
        assert res.json()["meta"]["total_pages"] == 2
        res = client.get("/api/v1/sessions?page=99&page_size=1", headers=_auth(token))
        assert res.json()["data"]["items"] == []
        assert res.json()["meta"]["total"] == 2

    def test_invalid_page_422(self):
        provider, client, token, _, _, _ = self._seed()
        res = client.get("/api/v1/sessions?page=0", headers=_auth(token))
        assert res.status_code == 422
        res = client.get("/api/v1/sessions?page_size=101", headers=_auth(token))
        assert res.status_code == 422
        res = client.get("/api/v1/sessions?status=deleted", headers=_auth(token))
        assert res.status_code == 422

    def test_other_user_sees_nothing(self):
        provider, client, token, _, _, _ = self._seed()
        token_b, _ = _register(client, "bob@example.com")
        res = client.get("/api/v1/sessions", headers=_auth(token_b))
        assert res.json()["meta"]["total"] == 0
        assert res.json()["data"]["items"] == []


class TestSessionDetailApi:
    def test_owner_200(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, user_id = _register(client, "alice@example.com")
            s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
            _append(provider, user_id, s["id"], role="USER", content="q", status="COMPLETED")
            res = client.get(f"/api/v1/sessions/{s['id']}", headers=_auth(token))
        assert res.status_code == 200
        data = res.json()["data"]
        assert data["id"] == s["id"]
        assert data["message_count"] == 1
        assert set(data.keys()) == {
            "id", "title", "status", "message_count", "last_message_at",
            "created_at", "updated_at",
        }

    def test_other_user_404(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
            token_b, _ = _register(client, "bob@example.com")
            res = client.get(f"/api/v1/sessions/{s['id']}", headers=_auth(token_b))
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "SESSION_NOT_FOUND"

    def test_missing_404_and_invalid_uuid_422(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, _ = _register(client, "alice@example.com")
            res = client.get(
                "/api/v1/sessions/99999999-9999-9999-9999-999999999999",
                headers=_auth(token),
            )
            assert res.status_code == 404
            res = client.get("/api/v1/sessions/not-a-uuid", headers=_auth(token))
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"


class TestMessagesApi:
    def _seed(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, user_id = _register(client, "alice@example.com")
            s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
            for i in range(5):
                _append(
                    provider, user_id, s["id"],
                    role="USER" if i % 2 == 0 else "ASSISTANT",
                    content=f"内容-{i}",
                    status="COMPLETED",
                    finish_reason="NORMAL" if i % 2 else None,
                )
            return provider, client, token, user_id, s

    def test_cursor_pagination(self):
        _, client, token, _, s = self._seed()
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages?after_sequence_no=0&limit=2",
            headers=_auth(token),
        )
        assert res.status_code == 200
        page1 = res.json()["data"]
        assert [m["sequence_no"] for m in page1["items"]] == [1, 2]
        assert page1["has_more"] is True
        assert page1["next_after_sequence_no"] == 2
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages?after_sequence_no=2&limit=2",
            headers=_auth(token),
        )
        page2 = res.json()["data"]
        assert [m["sequence_no"] for m in page2["items"]] == [3, 4]
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages?after_sequence_no=4&limit=2",
            headers=_auth(token),
        )
        page3 = res.json()["data"]
        assert [m["sequence_no"] for m in page3["items"]] == [5]
        assert page3["has_more"] is False

    def test_message_fields(self):
        _, client, token, _, s = self._seed()
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages", headers=_auth(token)
        )
        items = res.json()["data"]["items"]
        user = items[0]
        assert user["role"] == "user"
        assert user["intent"] is None
        assert user["citations"] == []
        assert user["suggestions"] == []
        assert user["finish_reason"] is None
        assert user["feedback"] is None
        ai = items[1]
        assert ai["role"] == "assistant"
        assert ai["finish_reason"] == "normal"
        assert ai["citations"] == []

    def test_other_user_messages_404(self):
        _, client, token, _, s = self._seed()
        token_b, _ = _register(client, "bob@example.com")
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages", headers=_auth(token_b)
        )
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "SESSION_NOT_FOUND"

    def test_limit_validation_422(self):
        _, client, token, _, s = self._seed()
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages?limit=0", headers=_auth(token)
        )
        assert res.status_code == 422
        res = client.get(
            f"/api/v1/sessions/{s['id']}/messages?after_sequence_no=-1",
            headers=_auth(token),
        )
        assert res.status_code == 422


class TestFeedbackApi:
    def _seed(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token, user_id = _register(client, "alice@example.com")
            s = client.post("/api/v1/sessions", json={}, headers=_auth(token)).json()["data"]
            _append(provider, user_id, s["id"], role="USER", content="q", status="COMPLETED")
            _append(
                provider, user_id, s["id"],
                role="ASSISTANT", content="a", status="COMPLETED",
                finish_reason="NORMAL",
            )
            _append(
                provider, user_id, s["id"],
                role="ASSISTANT", content="", status="FAILED",
                finish_reason="ERROR",
            )
            msgs = list(provider.session.messages.values())
            ai = next(m for m in msgs if m.status == "COMPLETED" and m.role == "ASSISTANT")
            failed = next(m for m in msgs if m.status == "FAILED")
            user_msg = next(m for m in msgs if m.role == "USER")
            return provider, client, token, user_id, ai.id, failed.id, user_msg.id

    def test_create_201_then_update_200(self):
        _, client, token, _, ai_id, _, _ = self._seed()
        url = f"/api/v1/messages/{ai_id}/feedback"
        res = client.put(url, json={"rating": "like", "comment": "不错"}, headers=_auth(token))
        assert res.status_code == 201
        body = res.json()["data"]
        first_id = body["id"]
        assert body["message_id"] == ai_id
        assert body["rating"] == "like"
        assert body["comment"] == "不错"
        res = client.put(
            url, json={"rating": "dislike", "comment": "改进"}, headers=_auth(token)
        )
        assert res.status_code == 200
        body = res.json()["data"]
        assert body["id"] == first_id
        assert body["rating"] == "dislike"
        assert body["comment"] == "改进"

    def test_comment_null_clears(self):
        _, client, token, _, ai_id, _, _ = self._seed()
        url = f"/api/v1/messages/{ai_id}/feedback"
        client.put(url, json={"rating": "like", "comment": "旧"}, headers=_auth(token))
        res = client.put(url, json={"rating": "like", "comment": None}, headers=_auth(token))
        assert res.status_code == 200
        assert res.json()["data"]["comment"] is None

    def test_delete_204_no_body_with_request_id(self):
        _, client, token, _, ai_id, _, _ = self._seed()
        url = f"/api/v1/messages/{ai_id}/feedback"
        client.put(url, json={"rating": "dislike"}, headers=_auth(token))
        res = client.delete(url, headers=_auth(token))
        assert res.status_code == 204
        assert res.content == b""
        assert res.headers.get("X-Request-ID")
        # 再删仍 204（幂等）
        res2 = client.delete(url, headers=_auth(token))
        assert res2.status_code == 204

    def test_failed_message_409(self):
        _, client, token, _, _, failed_id, _ = self._seed()
        url = f"/api/v1/messages/{failed_id}/feedback"
        res = client.put(url, json={"rating": "like"}, headers=_auth(token))
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "MESSAGE_NOT_FEEDBACKABLE"
        res = client.delete(url, headers=_auth(token))
        assert res.status_code == 409

    def test_user_message_409(self):
        _, client, token, _, _, _, user_msg_id = self._seed()
        url = f"/api/v1/messages/{user_msg_id}/feedback"
        res = client.put(url, json={"rating": "like"}, headers=_auth(token))
        assert res.status_code == 409

    def test_other_user_message_404(self):
        _, client, token, _, ai_id, _, _ = self._seed()
        token_b, _ = _register(client, "bob@example.com")
        res = client.put(
            f"/api/v1/messages/{ai_id}/feedback",
            json={"rating": "like"},
            headers=_auth(token_b),
        )
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "MESSAGE_NOT_FOUND"

    def test_missing_message_404(self):
        _, client, token, _, _, _, _ = self._seed()
        res = client.put(
            "/api/v1/messages/99999999-9999-9999-9999-999999999999/feedback",
            json={"rating": "like"},
            headers=_auth(token),
        )
        assert res.status_code == 404

    def test_validation_422(self):
        _, client, token, _, ai_id, _, _ = self._seed()
        url = f"/api/v1/messages/{ai_id}/feedback"
        for payload in (
            {"rating": "meh"},
            {"rating": "like", "comment": "字" * 1001},
            {"rating": "like", "extra": 1},
            {},
        ):
            res = client.put(url, json=payload, headers=_auth(token))
            assert res.status_code == 422, payload
            assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_feedback_appears_in_history(self):
        provider, client, token, _, ai_id, _, _ = self._seed()
        client.put(
            f"/api/v1/messages/{ai_id}/feedback",
            json={"rating": "dislike", "comment": "历史回读"},
            headers=_auth(token),
        )
        s = next(iter(provider.session.sessions.values()))
        res = client.get(f"/api/v1/sessions/{s.id}/messages", headers=_auth(token))
        ai = next(m for m in res.json()["data"]["items"] if m["role"] == "assistant")
        assert ai["feedback"] is not None
        assert ai["feedback"]["rating"] == "dislike"
        assert ai["feedback"]["comment"] == "历史回读"


class TestAuthAndConfigErrors:
    def test_all_endpoints_401_without_token(self):
        provider = SessionProvider()
        with _client(provider) as client:
            for method, url in (
                ("post", "/api/v1/sessions"),
                ("get", "/api/v1/sessions"),
                ("get", "/api/v1/sessions/11111111-1111-1111-1111-111111111111"),
                ("get", "/api/v1/sessions/11111111-1111-1111-1111-111111111111/messages"),
                ("put", "/api/v1/messages/11111111-1111-1111-1111-111111111111/feedback"),
                ("delete", "/api/v1/messages/11111111-1111-1111-1111-111111111111/feedback"),
            ):
                kwargs = {}
                if method in ("post", "put"):
                    kwargs["json"] = {}
                res = getattr(client, method)(url, **kwargs)
                assert res.status_code == 401, (method, url)
                assert res.json()["error"]["code"] == "UNAUTHORIZED"

    def test_auth_not_configured_503(self):
        with _client(settings=_settings(jwt_secret_key="")) as client:
            res = client.post("/api/v1/sessions", json={})
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"


class TestCorsPreflight:
    def test_preflight_allows_v03_methods_and_headers(self):
        with _client() as client:
            res = client.options(
                "/api/v1/messages/11111111-1111-1111-1111-111111111111/feedback",
                headers={
                    "Origin": "http://127.0.0.1:5173",
                    "Access-Control-Request-Method": "PUT",
                    "Access-Control-Request-Headers": "authorization,content-type,x-request-id",
                },
            )
        assert res.status_code == 200
        assert res.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
        allow_methods = res.headers["access-control-allow-methods"].upper()
        assert "POST" in allow_methods and "PUT" in allow_methods and "DELETE" in allow_methods
        assert res.headers["access-control-allow-origin"] != "*"

    def test_preflight_denied_for_unknown_origin(self):
        with _client() as client:
            res = client.options(
                "/api/v1/sessions",
                headers={
                    "Origin": "http://evil.example",
                    "Access-Control-Request-Method": "POST",
                },
            )
        assert res.headers.get("access-control-allow-origin") != "http://evil.example"
