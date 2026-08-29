"""USER permission matrix over the 9 v0.4 admin endpoints.

Covers REASONIX_v0.4.0 第 14 节验收：每个 ACTIVE 普通 USER 对全部 9 个管理
接口必须返回 403 FORBIDDEN；权限判断先于资源查询（不存在的知识库/文档 UUID
仍为 403，不能通过 404/409 探测资源）；上传被拒时不得进入应用级分块读取、
哈希或 storage 写入。
"""

import uuid

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.models.user import utc_now
from app.db.session import get_session
from app.main import create_app


class FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class FakeSession:
    def __init__(self):
        self.users = {}
        self.added = []

    async def get(self, model, ident):
        if model.__name__ == "User":
            return self.users.get(ident)
        return None

    async def execute(self, statement):
        compiled = statement.compile()
        params = compiled.params
        values = list(params.values())
        value = values[0] if values else None
        names = list(params.keys())
        if any("email" in name for name in names):
            return FakeResult(next((u for u in self.users.values() if u.email == value), None))
        if any("phone" in name for name in names):
            return FakeResult(next((u for u in self.users.values() if u.phone == value), None))
        return FakeResult(None)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        # 模拟 SQLAlchemy Python 侧 default（id/created_at/updated_at）
        for user in self.added:
            if user.id is None:
                user.id = str(uuid.uuid4())
            now = utc_now()
            if user.created_at is None:
                user.created_at = now
            if user.updated_at is None:
                user.updated_at = now
            self.users[user.id] = user
        self.added.clear()

    async def commit(self):
        pass

    async def rollback(self):
        pass


class SessionProvider:
    def __init__(self):
        self.session = FakeSession()

    async def __call__(self):
        yield self.session


def _settings() -> Settings:
    return Settings(
        app_version="0.4.0",
        jwt_secret_key="s" * 40,
        argon2_time_cost=2,
        argon2_memory_cost_kib=1024,
        argon2_parallelism=2,
        jwt_access_token_expire_seconds=86400,
    )


def _client(provider: SessionProvider | None = None):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: _settings()
    app.dependency_overrides[get_session] = provider or SessionProvider()
    return TestClient(app, raise_server_exceptions=False)


MISSING_KB = "00000000-0000-0000-0000-000000000001"
MISSING_DOC = "00000000-0000-0000-0000-000000000002"


class TestUserPermissionMatrix:
    def _user_token(self, client) -> str:
        res = client.post(
            "/api/v1/auth/register",
            json={"email": "plain@example.com", "password": "ExamplePass123!"},
        )
        assert res.status_code == 201
        assert res.json()["data"]["user"]["role"] == "user"
        return res.json()["data"]["access_token"]

    def test_all_9_admin_endpoints_forbidden_for_user(self):
        provider = SessionProvider()
        with _client(provider) as client:
            token = self._user_token(client)
            headers = {"Authorization": f"Bearer {token}"}
            cases = [
                ("POST", "/api/v1/knowledge-bases", {"name": "x", "description": "y"}),
                ("GET", "/api/v1/knowledge-bases", None),
                ("GET", f"/api/v1/knowledge-bases/{MISSING_KB}", None),
                ("PATCH", f"/api/v1/knowledge-bases/{MISSING_KB}", {"name": "z"}),
                (
                    "POST",
                    f"/api/v1/knowledge-bases/{MISSING_KB}/documents",
                    None,
                ),
                ("GET", f"/api/v1/knowledge-bases/{MISSING_KB}/documents", None),
                ("GET", f"/api/v1/documents/{MISSING_DOC}", None),
                ("POST", f"/api/v1/documents/{MISSING_DOC}/retry", None),
                ("DELETE", f"/api/v1/documents/{MISSING_DOC}", None),
            ]
            for method, path, body in cases:
                if method == "POST" and path.endswith("/documents"):
                    res = client.post(
                        path, files={"file": ("a.txt", b"data", "text/plain")}, headers=headers
                    )
                elif body is None:
                    res = client.request(method, path, headers=headers)
                else:
                    res = client.request(method, path, json=body, headers=headers)
                assert res.status_code == 403, f"{method} {path} -> {res.status_code}"
                assert res.json()["error"]["code"] == "FORBIDDEN", f"{method} {path}"
                assert res.json()["error"]["retryable"] is False, f"{method} {path}"

    def test_upload_rejected_before_app_processing(self, monkeypatch):
        """上传被拒：不得进入应用级分块读取/哈希/storage 写入。"""
        provider = SessionProvider()
        calls = {"upload": 0, "receive": 0}

        async def fake_upload(*args, **kwargs):
            calls["upload"] += 1
            raise AssertionError("upload must not be called")

        async def fake_receive(*args, **kwargs):
            calls["receive"] += 1
            raise AssertionError("storage receive must not be called")

        monkeypatch.setattr(
            "app.api.routers.documents.DocumentService.upload", fake_upload
        )
        monkeypatch.setattr(
            "app.storage.local_document_storage.LocalDocumentStorage.receive",
            fake_receive,
        )
        with _client(provider) as client:
            token = self._user_token(client)
            res = client.post(
                f"/api/v1/knowledge-bases/{MISSING_KB}/documents",
                files={"file": ("a.txt", b"data" * 1024, "text/plain")},
                headers={"Authorization": f"Bearer {token}"},
            )
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "FORBIDDEN"
        assert calls == {"upload": 0, "receive": 0}

    def test_forbidden_even_when_resource_exists(self, monkeypatch):
        """资源存在时 USER 也必须先被权限拒绝（不得落入 service 查询）。"""
        provider = SessionProvider()
        service_called = []

        async def fake_list_documents(*args, **kwargs):
            service_called.append(True)
            raise AssertionError("service must not run for USER")

        monkeypatch.setattr(
            "app.api.routers.documents.DocumentService.list_documents",
            fake_list_documents,
        )
        with _client(provider) as client:
            token = self._user_token(client)
            res = client.get(
                f"/api/v1/knowledge-bases/{MISSING_KB}/documents",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert res.status_code == 403
        assert service_called == []

    def test_missing_resource_still_403_not_404(self):
        """权限先于资源查询：不存在的 UUID 返回 403 而非 404/409，无法探测资源。

        依赖解析顺序由路由签名保证：get_current_admin 是第一个 Depends 参数，
        FastAPI 先解析依赖再解析 body/调用 handler，因此 USER 在资源查询前即被拒。
        """
        provider = SessionProvider()
        with _client(provider) as client:
            token = self._user_token(client)
            headers = {"Authorization": f"Bearer {token}"}
            probes = [
                ("GET", f"/api/v1/knowledge-bases/{MISSING_KB}", None),
                ("PATCH", f"/api/v1/knowledge-bases/{MISSING_KB}", {"name": "z"}),
                ("POST", f"/api/v1/knowledge-bases/{MISSING_KB}/documents", None),
                ("GET", f"/api/v1/knowledge-bases/{MISSING_KB}/documents", None),
                ("GET", f"/api/v1/documents/{MISSING_DOC}", None),
                ("POST", f"/api/v1/documents/{MISSING_DOC}/retry", None),
                ("DELETE", f"/api/v1/documents/{MISSING_DOC}", None),
            ]
            for method, path, body in probes:
                if method == "POST" and path.endswith("/documents"):
                    res = client.post(
                        path,
                        files={"file": ("a.txt", b"data", "text/plain")},
                        headers=headers,
                    )
                elif body is None:
                    res = client.request(method, path, headers=headers)
                else:
                    res = client.request(method, path, json=body, headers=headers)
                assert res.status_code == 403, f"{method} {path} -> {res.status_code}"
                assert res.json()["error"]["code"] == "FORBIDDEN"
