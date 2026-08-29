"""IndexDocumentHandler tests: pipeline stages, error classification, compensation."""

import pytest

from app.ai.indexing.config import build_index_config, config_hash_of
from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.db.models.user import utc_now
from app.storage.local_document_storage import LocalDocumentStorage, storage_key_for
from app.workers.handlers.base import PermanentJobError, RetryableJobError
from app.workers.handlers.index_document import IndexDocumentHandler

DOC_ID = "22222222-2222-2222-2222-222222222222"
KB_ID = "33333333-3333-3333-3333-333333333333"


def _settings(**kw) -> Settings:
    base = dict(
        embedding_api_key="sk-test",
        embedding_base_url="https://dashscope.test.invalid/api/v1",
        max_upload_size_mb=20,
    )
    base.update(kw)
    return Settings(**base)


def _doc(
    tmp_path,
    status="PROCESSING",
    content: bytes | None = None,
) -> tuple[Document, LocalDocumentStorage]:
    if content is None:
        content = ("测试文档内容。" * 20).encode("utf-8")
    storage = LocalDocumentStorage(tmp_path / "storage" / "documents")
    key = storage_key_for(KB_ID, DOC_ID, ".txt")
    final = storage.root / key
    final.parent.mkdir(parents=True, exist_ok=True)
    final.write_bytes(content)
    doc = Document(
        id=DOC_ID,
        knowledge_base_id=KB_ID,
        uploaded_by="11111111-1111-1111-1111-111111111111",
        original_name="a.txt",
        file_extension=".txt",
        mime_type="text/plain",
        file_size=len(content),
        storage_key=key,
        content_hash="h" * 64,
        status=status,
        chunk_count=0,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    return doc, storage


def _job(target="ver-1") -> DocumentJob:
    return DocumentJob(
        id="job-1",
        document_id=DOC_ID,
        target_index_version_id=target,
        operation="INDEX",
        status="RUNNING",
        idempotency_key="k1",
        attempt_count=1,
        max_attempts=3,
        available_at=utc_now(),
        created_at=utc_now(),
        updated_at=utc_now(),
    )


class FakeEmbedding:
    def __init__(self, error: Exception | None = None, dims: int = 1024) -> None:
        self.error = error
        self.dims = dims
        self.calls = 0

    async def embed_batch(self, texts: list[str]):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return (
            [tuple([0.1] * self.dims) for _ in texts],
            {"total_tokens": 0},
        )

    async def embed_texts(self, texts: list[str]):
        return type(
            "R", (), {"vectors": tuple(tuple([0.1] * self.dims) for _ in texts), "usage": {}}
        )()

    async def aclose(self) -> None:
        pass


class FakeVectorStore:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.upserted: list = []
        self.deleted: list[str] = []

    async def upsert_points(self, points: list) -> None:
        if self.error is not None:
            raise self.error
        self.upserted.extend(points)

    async def delete_document_points(
        self, document_id: str, index_version_id: str | None = None
    ) -> None:
        self.deleted.append(document_id)


def _ctx(**kw) -> dict:
    base = {
        "storage": None,
        "settings": None,
        "renew_lease": lambda: _true(),
        "check_owner": lambda: _true(),
    }
    base.update(kw)
    return base


async def _noop() -> None:
    return None


async def _true() -> bool:
    return True


def _handler(
    tmp_path,
    embedding=None,
    store=None,
    settings=None,
    heartbeat_interval: float | None = None,
) -> IndexDocumentHandler:
    storage = LocalDocumentStorage(tmp_path / "storage" / "documents")
    settings = settings or _settings()
    return IndexDocumentHandler(
        storage=storage,
        settings=settings,
        embedding_provider=embedding or FakeEmbedding(),
        vector_store=store or FakeVectorStore(),
        config_hash=config_hash_of(build_index_config(settings)),
        heartbeat_interval=heartbeat_interval,
    )


class TestIndexHandler:
    async def test_success_flow_returns_chunks(self, tmp_path):
        doc, _ = _doc(tmp_path)
        handler = _handler(tmp_path)
        result = await handler.handle(_job(), doc, _ctx())
        assert result.index_version_id == "ver-1"
        assert result.chunk_count is not None and result.chunk_count >= 1
        assert result.parser_version == "text-structure-v1"
        assert len(result.chunks) == result.chunk_count
        assert result.chunks[0].id

    async def test_missing_file_permanent_parse(self, tmp_path):
        doc, storage = _doc(tmp_path)
        key = doc.storage_key
        final = storage.root / key
        final.unlink()
        handler = _handler(tmp_path)
        with pytest.raises(PermanentJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "PARSE"

    async def test_undecodable_bytes_permanent_parse(self, tmp_path):
        doc, _ = _doc(tmp_path, content=b"\x81\x40\xff not text \x00\x01\x02")
        handler = _handler(tmp_path)
        with pytest.raises(PermanentJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "PARSE"
        assert exc.value.code == "TEXT_DECODE_FAILED"

    async def test_embed_retryable_error(self, tmp_path):
        from app.ai.providers.embedding import EmbeddingError

        doc, _ = _doc(tmp_path)
        embedding = FakeEmbedding(
            error=EmbeddingError("EMBEDDING_TIMEOUT", "超时", retryable=True)
        )
        handler = _handler(tmp_path, embedding=embedding)
        with pytest.raises(RetryableJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "EMBED"
        assert exc.value.code == "EMBEDDING_TIMEOUT"

    async def test_embed_permanent_error(self, tmp_path):
        from app.ai.providers.embedding import EmbeddingError

        doc, _ = _doc(tmp_path)
        embedding = FakeEmbedding(
            error=EmbeddingError("EMBEDDING_AUTH_FAILED", "鉴权失败", retryable=False)
        )
        handler = _handler(tmp_path, embedding=embedding)
        with pytest.raises(PermanentJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "EMBED"

    async def test_qdrant_retryable_error(self, tmp_path):
        from app.ai.providers.vector_store import QdrantIndexError

        doc, _ = _doc(tmp_path)
        store = FakeVectorStore(
            error=QdrantIndexError("QDRANT_UNAVAILABLE", "不可用", retryable=True)
        )
        handler = _handler(tmp_path, store=store)
        with pytest.raises(RetryableJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "INDEX"

    async def test_qdrant_permanent_error_compensates(self, tmp_path):
        from app.ai.providers.vector_store import QdrantIndexError

        doc, _ = _doc(tmp_path)
        store = FakeVectorStore(
            error=QdrantIndexError("QDRANT_OPERATION_FAILED", "失败", retryable=False)
        )
        handler = _handler(tmp_path, store=store)
        with pytest.raises(PermanentJobError) as exc:
            await handler.handle(_job(), doc, _ctx())
        assert exc.value.stage == "INDEX"
        assert DOC_ID in store.deleted  # 终态前精确补偿清理

    async def test_lease_lost_aborts(self, tmp_path):
        async def _lost() -> bool:
            return False

        doc, _ = _doc(tmp_path)
        handler = _handler(tmp_path)
        with pytest.raises(RetryableJobError) as exc:
            await handler.handle(_job(), doc, _ctx(check_owner=_lost))
        assert exc.value.code == "LEASE_LOST"

    async def test_markdown_source_type(self, tmp_path):
        md = "# 标题\n\n## 小节\n\n正文内容。" * 20
        doc, _ = _doc(tmp_path, content=md.encode("utf-8"))
        doc.file_extension = ".md"
        handler = _handler(tmp_path)
        result = await handler.handle(_job(), doc, _ctx())
        assert result.chunk_count >= 1
        assert result.chunks[0].metadata_json["source_type"] == "markdown"

    async def test_lease_heartbeat_runs_during_slow_embed(self, tmp_path):
        # 时间驱动心跳：没有任何批次边界/完成的慢 Embedding 期间心跳仍运行
        import asyncio

        settings = _settings(embedding_batch_size=1, qdrant_upsert_batch_size=1)
        doc, _ = _doc(tmp_path, content=("多段落内容。" * 150).encode("utf-8"))
        renew_count = 0
        release = asyncio.Event()

        async def counting_renew() -> bool:
            nonlocal renew_count
            renew_count += 1
            return True

        class SlowEmbedding(FakeEmbedding):
            async def embed_batch(self, texts: list[str]):
                self.calls += 1
                if self.calls == 1:
                    await release.wait()  # 第一个批次挂起，期间心跳应运行
                return ([tuple([0.1] * self.dims) for _ in texts], {"total_tokens": 0})

        handler = _handler(
            tmp_path,
            settings=settings,
            embedding=SlowEmbedding(),
            heartbeat_interval=0.01,
        )
        task = asyncio.create_task(
            handler.handle(_job(), doc, _ctx(renew_lease=counting_renew))
        )
        # 等待心跳至少触发一次续租（慢调用仍挂起中）
        for _ in range(200):
            if renew_count >= 1:
                break
            await asyncio.sleep(0.01)
        assert renew_count >= 1, "慢 Embedding 调用期间心跳未运行"
        release.set()
        result = await task
        assert result.chunk_count >= 1
        assert renew_count >= 1

    async def test_lease_lost_prevents_success(self, tmp_path):
        # 续租返回 False → 心跳判定丢失 → 任务不能成功
        settings = _settings()
        doc, _ = _doc(tmp_path)
        renew_calls = 0

        async def failing_renew() -> bool:
            nonlocal renew_calls
            renew_calls += 1
            return False  # 首次续租即失败

        handler = _handler(tmp_path, settings=settings, heartbeat_interval=0.01)
        with pytest.raises(RetryableJobError) as exc:
            await handler.handle(_job(), doc, _ctx(renew_lease=failing_renew))
        assert exc.value.code == "LEASE_LOST"

    async def test_heartbeat_exception_safe_convergence(self, tmp_path):
        # 心跳自身异常：安全收敛为丢失，不泄漏异常、不遗留后台任务
        import asyncio

        settings = _settings()
        doc, _ = _doc(tmp_path)

        async def exploding_renew() -> bool:
            raise RuntimeError("secret heartbeat detail")

        before = {t for t in asyncio.all_tasks() if t.get_name() == "lease-heartbeat"}
        handler = _handler(tmp_path, settings=settings, heartbeat_interval=0.01)
        with pytest.raises(RetryableJobError) as exc:
            await handler.handle(_job(), doc, _ctx(renew_lease=exploding_renew))
        assert exc.value.code == "LEASE_LOST"
        await asyncio.sleep(0.02)
        after = {t for t in asyncio.all_tasks() if t.get_name() == "lease-heartbeat"}
        assert after == before  # 心跳任务已停止，无残留

    async def test_heartbeat_stops_after_success(self, tmp_path):
        import asyncio

        doc, _ = _doc(tmp_path)
        handler = _handler(tmp_path, heartbeat_interval=0.01)
        result = await handler.handle(_job(), doc, _ctx())
        assert result.chunk_count >= 1
        await asyncio.sleep(0.02)
        remaining = {
            t for t in asyncio.all_tasks() if t.get_name() == "lease-heartbeat"
        }
        assert not remaining


class TestHybridPoints:
    async def test_points_carry_named_dense_and_bm25_document(self, tmp_path):
        doc, _ = _doc(tmp_path)
        store = FakeVectorStore()
        handler = _handler(tmp_path, store=store)
        result = await handler.handle(_job("ver-1"), doc, _ctx())
        assert result.chunk_count >= 1
        assert len(store.upserted) == result.chunk_count
        vector = store.upserted[0].vector
        assert "dense" in vector
        assert len(vector["dense"]) == 1024
        assert "bm25" in vector
        bm25 = vector["bm25"]
        assert bm25.model == "qdrant/bm25"
        options = bm25.options
        assert options["tokenizer"] == "multilingual"
        assert options["lowercase"] is True
        assert options["ascii_folding"] is False
        assert options["k"] == 1.2
        assert options["b"] == 0.75
        assert options["avg_len"] == 256
        assert options["language"] == "none"  # 1.18.2 语言中立禁用形式
        assert "stemmer" not in options
        assert options["stopwords"] == {"languages": [], "custom": []}

    async def test_compensation_is_version_scoped(self, tmp_path):
        from app.ai.providers.vector_store import QdrantIndexError

        class ScopedDeleteStore(FakeVectorStore):
            def __init__(self) -> None:
                super().__init__(
                    error=QdrantIndexError("QDRANT_OPERATION_FAILED", "失败", retryable=False)
                )
                self.deleted_with_version: list = []

            async def delete_document_points(
                self, document_id: str, index_version_id: str | None = None
            ) -> None:
                self.deleted_with_version.append((document_id, index_version_id))

        doc, _ = _doc(tmp_path)
        store = ScopedDeleteStore()
        handler = _handler(tmp_path, store=store)
        with pytest.raises(PermanentJobError):
            await handler.handle(_job("ver-1"), doc, _ctx())
        assert store.deleted_with_version == [(DOC_ID, "ver-1")]
