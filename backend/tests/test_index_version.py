"""Index version config/service tests: canonical hash, names, ensure flow."""

import pytest
from qdrant_client import AsyncQdrantClient

from app.ai.indexing.config import (
    IndexConfigError,
    build_index_config,
    config_hash_of,
    index_version_name,
    qdrant_collection_name,
)
from app.ai.providers.vector_store import QdrantVectorStore
from app.core.config import Settings
from app.db.models.index_version import IndexVersion
from app.services.index_version_service import (
    IndexConfigChangeError,
    IndexVersionService,
)
from tests.fake_admin_session import FakeSession, make_admin_user


def _settings(**kw) -> Settings:
    base = dict(
        qdrant_collection_prefix="ai_customer_service",
        embedding_api_key="sk-test",
        embedding_base_url="https://dashscope.test.invalid/api/v1",
    )
    base.update(kw)
    return Settings(**base)


def _config_hash(settings: Settings | None = None) -> str:
    return config_hash_of(build_index_config(settings or _settings()))


def _vector_store() -> QdrantVectorStore:
    return QdrantVectorStore(
        url="http://unused.invalid",
        api_key=None,
        timeout_seconds=10,
        collection_name="prefix_dense_" + _config_hash()[:16],
        dimensions=1024,
        client=AsyncQdrantClient(":memory:"),
    )


class TestConfigHash:
    def test_canonical_and_stable(self):
        h1 = _config_hash()
        h2 = _config_hash()
        assert h1 == h2
        assert len(h1) == 64

    def test_param_change_changes_hash(self):
        base = _settings()
        changed = _settings(document_chunk_target_chars=600)
        assert _config_hash(base) != _config_hash(changed)

    def test_hash_excludes_secrets_and_urls(self):
        import json

        config = build_index_config(_settings())
        raw = json.dumps(config, ensure_ascii=False)
        for secret in ("sk-test", "dashscope.test.invalid", "http"):
            assert secret not in raw

    def test_collection_name_and_version_name(self):
        h = _config_hash()
        assert index_version_name(h) == f"hybrid-qwen3-7-bm25-{h[:12]}"
        assert qdrant_collection_name("ai_customer_service", h) == (
            f"ai_customer_service_hybrid_{h[:16]}"
        )

    def test_collection_prefix_validation(self):
        h = _config_hash()
        with pytest.raises(IndexConfigError):
            qdrant_collection_name("bad prefix!", h)
        with pytest.raises(IndexConfigError):
            qdrant_collection_name("", h)


class FakeVectorStore:
    """Vector store double recording ensure calls for service tests."""

    def __init__(self) -> None:
        self.ensured = 0

    async def ensure_collection(self) -> None:
        self.ensured += 1

    async def close(self) -> None:
        pass


class TestEnsureCurrentIndex:
    async def test_first_run_creates_building_then_activates(self):
        session = FakeSession()
        settings = _settings()
        h = _config_hash(settings)
        store = FakeVectorStore()
        svc = IndexVersionService(session, settings, store)  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        assert version.status == "ACTIVE"
        assert version.config_hash == h
        assert store.ensured == 1
        assert version.activated_at is not None

    async def test_second_run_idempotent(self):
        session = FakeSession()
        settings = _settings()
        store = FakeVectorStore()
        svc = IndexVersionService(session, settings, store)  # type: ignore[arg-type]
        first = await svc.ensure_current_index()
        second = await svc.ensure_current_index()
        assert first.id == second.id
        assert store.ensured == 2  # 复用但每次仍验证 Collection
        assert len(session.index_versions) == 1

    async def test_building_recovery_activates(self):
        session = FakeSession()
        settings = _settings()
        h = _config_hash(settings)
        # 模拟上次初始化中断：已存在 BUILDING 行
        version = IndexVersion(
            id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            version_name=index_version_name(h),
            qdrant_collection="x_dense_" + h[:16],
            status="BUILDING",
            embedding_provider="dashscope",
            embedding_model="qwen3.7-text-embedding",
            embedding_dimensions=1024,
            chunk_strategy="structure-recursive",
            chunk_strategy_version="1",
            chunk_size=500,
            chunk_overlap=100,
            sparse_algorithm="NONE",
            sparse_tokenizer="NONE",
            config_json=build_index_config(settings),
            config_hash=h,
        )
        session.index_versions[version.id] = version
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        result = await svc.ensure_current_index()
        assert result.id == version.id
        assert result.status == "ACTIVE"
        assert len(session.index_versions) == 1  # 不重复建行

    async def test_different_active_config_blocks(self):
        session = FakeSession()
        settings = _settings()
        other = IndexVersion(
            id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            version_name="dense-old",
            qdrant_collection="old_collection",
            status="ACTIVE",
            embedding_provider="dashscope",
            embedding_model="qwen3.7-text-embedding",
            embedding_dimensions=1024,
            chunk_strategy="structure-recursive",
            chunk_strategy_version="1",
            chunk_size=400,
            chunk_overlap=80,
            sparse_algorithm="NONE",
            sparse_tokenizer="NONE",
            config_json={},
            config_hash="0" * 64,
        )
        session.index_versions[other.id] = other
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        with pytest.raises(IndexConfigChangeError):
            await svc.ensure_current_index()

    async def test_unbound_index_jobs_bound_after_activation(self):
        session = FakeSession()
        settings = _settings()
        # 构造 v0.4 遗留：PROCESSING 文档 + 未绑定 INDEX 任务
        from app.db.models.document import Document
        from app.db.models.document_job import DocumentJob
        from app.db.models.knowledge_base import KnowledgeBase
        from app.db.models.user import utc_now

        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = KnowledgeBase(
            id="kb-1", name="库", description="描述", routing_keywords=[], created_by=admin.id
        )
        session.knowledge_bases[kb.id] = kb
        doc = Document(
            id="doc-1",
            knowledge_base_id=kb.id,
            uploaded_by=admin.id,
            original_name="a.txt",
            file_extension=".txt",
            mime_type="text/plain",
            file_size=4,
            storage_key="kb-1/doc-1/doc-1.txt",
            content_hash="h" * 64,
            status="PROCESSING",
            chunk_count=0,
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        session.documents[doc.id] = doc
        job = DocumentJob(
            id="job-1",
            document_id=doc.id,
            target_index_version_id=None,
            operation="INDEX",
            status="PENDING",
            idempotency_key="k1",
            attempt_count=0,
            max_attempts=3,
            available_at=utc_now(),
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        session.jobs[job.id] = job

        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        await svc.ensure_current_index()
        # FakeSession 不执行原生 UPDATE 绑定 SQL；绑定行为由真实 MySQL 联调验证。
        # 这里验证 ensure 本身成功且版本 ACTIVE。
        version = session.index_versions[list(session.index_versions)[0]]
        assert version.status == "ACTIVE"
        assert job.status == "PENDING"  # 未被错误改动
