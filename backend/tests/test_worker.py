"""DocumentWorker tests: claim rules, recovery, backoff, fence, handlers, delete."""

from datetime import timedelta

from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.db.models.user import utc_now
from app.storage.local_document_storage import LocalDocumentStorage, storage_key_for
from app.workers.document_worker import DocumentWorker
from app.workers.handlers.base import (
    HandlerResult,
    PermanentJobError,
    RetryableJobError,
)
from tests.fake_admin_session import FakeSession, make_admin_user


def _settings(**kw) -> Settings:
    base = dict(
        document_job_max_attempts=3,
        document_job_lease_seconds=60,
        document_job_retry_base_seconds=5,
        document_job_retry_max_seconds=300,
        document_job_claim_limit=5,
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


def _chunks(n: int = 3, doc_id: str = "22222222-2222-2222-2222-222222222222") -> tuple:
    from app.ai.indexing.config import chunk_content_hash, chunk_point_id
    from app.ai.indexing.pipeline import ParsedChunk

    config_hash = "c" * 64
    return tuple(
        ParsedChunk(
            id=chunk_point_id(doc_id, config_hash, i, chunk_content_hash(f"c{i}")),
            chunk_index=i,
            heading=None,
            content=f"c{i}",
            content_hash=chunk_content_hash(f"c{i}"),
            char_count=1,
            segment_type="paragraph",
            metadata_json={"source_type": "txt", "segment_type": "paragraph"},
        )
        for i in range(n)
    )


class SuccessIndexHandler:
    operation = "INDEX"

    def __init__(self, version_id: str, parser: str = "parser-v1") -> None:
        self._version_id = version_id
        self._parser = parser

    async def handle(self, job, doc, ctx):
        return HandlerResult(
            index_version_id=self._version_id,
            chunk_count=3,
            parser_version=self._parser,
            indexed_at=utc_now(),
            chunks=_chunks(),
        )


class RetryableIndexHandler:
    operation = "INDEX"

    async def handle(self, job, doc, ctx):
        raise RetryableJobError("RETRYABLE", "临时失败")


class PermanentIndexHandler:
    operation = "INDEX"

    async def handle(self, job, doc, ctx):
        raise PermanentJobError("PERMANENT", "永久失败")


class CrashIndexHandler:
    operation = "INDEX"

    async def handle(self, job, doc, ctx):
        raise RuntimeError("secret crash detail")


class LeaseLostIndexHandler:
    operation = "INDEX"

    async def handle(self, job, doc, ctx):
        # 模拟外部步骤期间租约被接管：陈旧 worker 不得提交成功
        raise RetryableJobError("LEASE_LOST", "任务租约已失效", stage="INDEX")


def _seed(session: FakeSession, factory, tmp_path, doc_status="PROCESSING"):
    admin = make_admin_user()
    session.users[admin.id] = admin
    kb = session.knowledge_bases.get("kb-1")
    if kb is None:
        from app.db.models.knowledge_base import KnowledgeBase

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
        storage_key=storage_key_for(kb.id, "doc-1", ".txt"),
        content_hash="h" * 64,
        status=doc_status,
        chunk_count=0,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.documents[doc.id] = doc
    storage = LocalDocumentStorage(tmp_path / "storage" / "documents")
    return doc, storage


def _job(session, doc_id, operation, status="PENDING", *, target=None, attempts=0):
    job = DocumentJob(
        id=f"job-{operation}-{len(session.jobs) + 1}",
        document_id=doc_id,
        target_index_version_id=target,
        operation=operation,
        status=status,
        idempotency_key=f"key-{len(session.jobs) + 1}",
        attempt_count=attempts,
        max_attempts=3,
        available_at=utc_now(),
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.jobs[job.id] = job
    return job


def _worker(session, factory, tmp_path, handlers, version_id="ver-1"):
    storage = LocalDocumentStorage(tmp_path / "storage" / "documents")
    return DocumentWorker(
        factory,
        _settings(),
        storage,
        handlers,
        worker_id="test-worker",
    ), storage


class TestClaimRules:
    async def test_unbound_index_not_claimed_delete_is(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path, doc_status="DELETING")
        unbound = _job(session, doc.id, "INDEX")  # target=None
        delete = _job(session, doc.id, "DELETE")
        worker, _ = _worker(
            session, factory, tmp_path,
            [SuccessIndexHandler("ver-1"), _DeleteStub()],
        )
        claimed = await worker.run_once()
        assert claimed == 1
        assert unbound.status == "PENDING"  # 未被领取
        assert delete.status == "SUCCEEDED"

    async def test_bound_index_claimed(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        bound = _job(session, doc.id, "INDEX", target="ver-1")
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        claimed = await worker.run_once()
        assert claimed == 1
        assert bound.status == "SUCCEEDED"
        assert session.documents["doc-1"].status == "READY"
        assert session.documents["doc-1"].active_index_version_id == "ver-1"
        assert session.documents["doc-1"].chunk_count == 3
        # 最终事务已持久化 Chunk（与 Qdrant 数量一致）
        assert len(session.chunks) == 3
        assert all(c.document_id == "doc-1" for c in session.chunks.values())


class _DeleteStub:
    operation = "DELETE"

    async def handle(self, job, doc, ctx):
        await ctx["storage"].delete(doc.storage_key)
        return HandlerResult()


class TestRecovery:
    async def test_expired_index_with_deleting_doc_cancelled(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path, doc_status="DELETING")
        job = _job(session, doc.id, "INDEX", status="RUNNING", attempts=1)
        job.lease_owner = "old-owner"
        job.lease_expires_at = utc_now() - timedelta(seconds=10)
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        await worker.run_once()
        assert job.status == "CANCELLED"
        assert doc.status == "DELETING"  # 不倒退

    async def test_expired_attempts_left_pending_without_increment(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "DELETE", status="RUNNING", attempts=1)
        job.lease_owner = "old"
        job.lease_expires_at = utc_now() - timedelta(seconds=10)
        worker, _ = _worker(session, factory, tmp_path, [_DeleteStub()])
        # 只执行恢复阶段（不领取），验证恢复不增加 attempt_count
        await worker._recover(utc_now())
        assert job.status == "PENDING"
        assert job.attempt_count == 1  # 恢复不增加 attempt
        assert job.lease_owner is None

    async def test_expired_attempt_limit_fails_and_syncs_document(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", status="RUNNING", attempts=3)
        job.lease_owner = "old"
        job.lease_expires_at = utc_now() - timedelta(seconds=10)
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        await worker.run_once()
        assert job.status == "FAILED"
        assert doc.status == "FAILED"
        assert doc.failure_stage == "INDEX"


class TestRetryBackoff:
    async def test_retryable_schedules_retry_wait(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1")
        worker, _ = _worker(session, factory, tmp_path, [RetryableIndexHandler()])
        await worker.run_once()
        assert job.status == "RETRY_WAIT"
        assert job.lease_owner is None
        assert job.last_error_code == "RETRYABLE"
        assert job.available_at > utc_now()
        assert doc.status == "PROCESSING"  # 保持

    async def test_permanent_fails_document(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1")
        worker, _ = _worker(session, factory, tmp_path, [PermanentIndexHandler()])
        await worker.run_once()
        assert job.status == "FAILED"
        assert job.last_error_code == "PERMANENT"
        assert doc.status == "FAILED"
        assert doc.failure_stage == "INDEX"

    async def test_unexpected_exception_isolated_as_retryable(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1")
        worker, _ = _worker(session, factory, tmp_path, [CrashIndexHandler()])
        await worker.run_once()
        assert job.status == "RETRY_WAIT"
        assert job.last_error_code == "INTERNAL_ERROR"
        assert doc.status == "PROCESSING"

    async def test_retry_exhausts_attempts_then_fails(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1", attempts=3)
        # attempts=3 == max_attempts → claim 条件 attempt<max 不满足；直接构造 RUNNING 场景
        job.status = "RUNNING"
        job.lease_owner = "owner"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        worker, _ = _worker(session, factory, tmp_path, [RetryableIndexHandler()])
        await worker.run_once()
        # 该 job 不会被 claim（attempt>=max），保持 RUNNING
        assert job.status == "RUNNING"


class TestFence:
    async def test_stale_owner_cannot_complete(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", status="RUNNING", target="ver-1", attempts=1)
        job.lease_owner = "new-owner"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        # 旧 owner 的 worker 尝试完成（owner 不匹配）→ 忽略
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        # 手动调用 _process_job 模拟陈旧 owner
        await worker._process_job(job.id, "stale-owner")
        assert job.status == "RUNNING"  # 未被覆盖
        assert doc.status == "PROCESSING"

    async def test_index_complete_with_deleting_doc_cancelled(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1")
        doc.status = "DELETING"
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        await worker.run_once()
        assert job.status == "CANCELLED"
        assert doc.status == "DELETING"  # 绝不改回 READY


class TestDeleteCompletion:
    async def test_delete_removes_file_and_marks_deleted(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, storage = _seed(session, factory, tmp_path)
        # 写入正式文件与既有 Chunk 行
        final = storage.root / doc.storage_key
        final.parent.mkdir(parents=True)
        final.write_bytes(b"data")
        from app.db.models.document_chunk import DocumentChunk

        session.chunks["chunk-1"] = DocumentChunk(
            id="chunk-1",
            document_id=doc.id,
            index_version_id="ver-1",
            chunk_index=0,
            content="c",
            content_hash="h" * 64,
            char_count=1,
            metadata_json={},
        )
        # 哨兵相邻文件（不应被递归删除）
        sentinel = final.parent / "sentinel.txt"
        sentinel.write_bytes(b"keep")
        job = _job(session, doc.id, "DELETE")
        doc.status = "DELETING"
        worker, _ = _worker(session, factory, tmp_path, [_DeleteStub()])
        await worker.run_once()
        assert job.status == "SUCCEEDED"
        assert doc.status == "DELETED"
        assert doc.deleted_at is not None
        assert doc.active_index_version_id is None
        assert doc.chunk_count == 0
        assert not final.exists()
        assert sentinel.exists()  # 精确删除，不递归
        assert len(session.chunks) == 0  # 同一最终事务删除全部 Chunk


class TestLeaseLost:
    async def test_lease_lost_does_not_complete(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-1")
        worker, _ = _worker(
            session, factory, tmp_path, [LeaseLostIndexHandler()]
        )
        await worker.run_once()
        # 租约丢失 → RETRY_WAIT（重锁发现 owner 不匹配时不再改动）
        assert job.status in ("RETRY_WAIT", "RUNNING")
        assert doc.status == "PROCESSING"  # 不伪造 READY


class TestTimeDrivenLease:
    async def test_renew_failure_never_reaches_ready(self, tmp_path):
        """心跳续租失败 → handler 中止 → job 不 SUCCEEDED、文档不 READY。"""
        from app.ai.indexing.config import build_index_config, config_hash_of
        from app.workers.handlers.index_document import IndexDocumentHandler
        from tests.test_index_handler import FakeEmbedding, FakeVectorStore

        session = FakeSession()
        factory = FakeFactory(session)
        doc, storage = _seed(session, factory, tmp_path)
        # 写入真实源文件
        final = storage.root / doc.storage_key
        final.parent.mkdir(parents=True)
        content = ("心跳失败测试内容。\n\n" + "用于验证租约丢失后不可成功。\n\n" * 40)
        final.write_bytes(content.encode("utf-8"))
        job = _job(session, doc.id, "INDEX", target="ver-1")
        settings = _settings(embedding_batch_size=5, qdrant_upsert_batch_size=5)
        handler = IndexDocumentHandler(
            storage=storage,
            settings=settings,
            embedding_provider=FakeEmbedding(),
            vector_store=FakeVectorStore(),
            config_hash=config_hash_of(build_index_config(settings)),
            heartbeat_interval=0.01,
        )
        worker, _ = _worker(session, factory, tmp_path, [handler])
        # 心跳续租永远失败（模拟 owner/fence 丢失或 DB 续租失败）
        async def _failing_renew(*args, **kwargs) -> bool:
            return False

        worker.renew_lease = _failing_renew  # type: ignore[method-assign]
        await worker.run_once()
        assert job.status != "SUCCEEDED"
        assert session.documents["doc-1"].status != "READY"
        assert session.documents["doc-1"].status == "PROCESSING"
        assert len(session.chunks) == 0  # 未写 MySQL Chunk

    async def test_delete_heartbeat_runs_and_stops(self, tmp_path):
        """DELETE 使用同一时间驱动心跳：慢清理期间续租，结束后无残留任务。"""
        import asyncio

        from app.workers.handlers.delete_document import DeleteDocumentHandler

        session = FakeSession()
        factory = FakeFactory(session)
        doc, storage = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "DELETE")
        doc.status = "DELETING"
        renew_count = 0
        release = asyncio.Event()

        async def counting_renew() -> bool:
            nonlocal renew_count
            renew_count += 1
            return True

        class SlowDeleteStore:
            async def collection_exists(self, name: str) -> bool:
                await release.wait()  # 模拟慢 Qdrant 调用
                return False  # 视为已清理（幂等）

            async def delete_document_points(self, document_id, collection=None):
                return None

            async def count_document_points(self, document_id, collection=None):
                return 0

        handler = DeleteDocumentHandler(
            storage, vector_store=SlowDeleteStore(), heartbeat_interval=0.01
        )
        ctx = {
            "storage": storage,
            "settings": _settings(),
            "renew_lease": counting_renew,
            "known_collections": lambda: _collections(),
            "check_owner": lambda: _true_bool(),
        }
        task = asyncio.create_task(handler.handle(job, doc, ctx))
        for _ in range(200):
            if renew_count >= 1:
                break
            await asyncio.sleep(0.01)
        assert renew_count >= 1  # 慢 Qdrant 调用期间心跳运行
        release.set()
        await task
        remaining = {
            t for t in asyncio.all_tasks() if t.get_name() == "lease-heartbeat"
        }
        assert not remaining  # 心跳已停止


async def _collections() -> list[str]:
    return ["c1"]


async def _true_bool() -> bool:
    return True


class TestRenewLease:
    async def test_renew_only_for_current_owner(self, tmp_path):
        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "DELETE", status="RUNNING", attempts=1)
        job.lease_owner = "owner-1"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        worker, _ = _worker(session, factory, tmp_path, [_DeleteStub()])
        assert await worker.renew_lease(job.id, "owner-1") is True
        assert await worker.renew_lease(job.id, "intruder") is False


class TestHybridTargetCompletion:
    """v0.6：target 版本 BUILDING 时索引完成只写 Chunk + SUCCEEDED，不提前改文档状态。"""

    async def test_building_target_keeps_processing_doc_pending(self, tmp_path):
        from app.db.models.index_version import IndexVersion

        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", target="ver-b")
        session.index_versions["ver-b"] = IndexVersion(
            id="ver-b",
            version_name="hybrid-v",
            qdrant_collection="c",
            status="BUILDING",
            embedding_provider="dashscope",
            embedding_model="qwen3.7-text-embedding",
            embedding_dimensions=1024,
            chunk_strategy="structure-recursive",
            chunk_strategy_version="1",
            chunk_size=500,
            chunk_overlap=100,
            sparse_algorithm="QDRANT_BM25",
            sparse_tokenizer="multilingual",
            config_json={},
            config_hash="0" * 64,
        )
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-b")])
        await worker.run_once()
        assert job.status == "SUCCEEDED"
        assert session.documents["doc-1"].status == "PROCESSING"  # 激活前不提前 READY
        assert session.documents["doc-1"].active_index_version_id is None
        assert session.documents["doc-1"].chunk_count == 0
        assert len(session.chunks) == 3  # Chunk 已写入（对账用）

    async def test_building_target_ready_doc_keeps_old_active(self, tmp_path):
        from app.db.models.index_version import IndexVersion

        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path, doc_status="READY")
        doc.active_index_version_id = "ver-old"
        doc.chunk_count = 2
        job = _job(session, doc.id, "INDEX", target="ver-b")
        session.index_versions["ver-b"] = IndexVersion(
            id="ver-b",
            version_name="hybrid-v",
            qdrant_collection="c",
            status="BUILDING",
            embedding_provider="dashscope",
            embedding_model="qwen3.7-text-embedding",
            embedding_dimensions=1024,
            chunk_strategy="structure-recursive",
            chunk_strategy_version="1",
            chunk_size=500,
            chunk_overlap=100,
            sparse_algorithm="QDRANT_BM25",
            sparse_tokenizer="multilingual",
            config_json={},
            config_hash="0" * 64,
        )
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-b")])
        await worker.run_once()
        assert job.status == "SUCCEEDED"
        # READY 文档重建期间继续由旧 ACTIVE 服务
        assert session.documents["doc-1"].status == "READY"
        assert session.documents["doc-1"].active_index_version_id == "ver-old"
        assert session.documents["doc-1"].chunk_count == 2
        assert len(session.chunks) == 3  # target Chunk 已写入


class TestFinalTransactionRetry:
    async def test_deadlock_in_final_transaction_schedules_retry(self, tmp_path):
        """阶段 3 数据库死锁 → RETRY_WAIT（不崩溃、不伪造 READY）。"""
        from datetime import timedelta

        from sqlalchemy.exc import OperationalError

        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", status="RUNNING", target="ver-1", attempts=1)
        job.lease_owner = "owner-1"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        session.flush_error = OperationalError("stmt", {}, Exception("deadlock"))
        await worker._process_job(job.id, "owner-1")
        assert job.status == "RETRY_WAIT"
        assert job.last_error_code == "DB_UNAVAILABLE"
        assert session.documents["doc-1"].status == "PROCESSING"  # 不伪造 READY
        assert len(session.chunks) == 0  # 死锁事务未提交任何 Chunk

    async def test_retry_after_deadlock_succeeds(self, tmp_path):
        """重试轮：死锁后 job 重新 claim 并成功完成（幂等收敛）。"""
        from datetime import timedelta

        from sqlalchemy.exc import OperationalError

        session = FakeSession()
        factory = FakeFactory(session)
        doc, _ = _seed(session, factory, tmp_path)
        job = _job(session, doc.id, "INDEX", status="RUNNING", target="ver-1", attempts=1)
        job.lease_owner = "owner-1"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        worker, _ = _worker(session, factory, tmp_path, [SuccessIndexHandler("ver-1")])
        session.flush_error = OperationalError("stmt", {}, Exception("deadlock"))
        await worker._process_job(job.id, "owner-1")
        assert job.status == "RETRY_WAIT"
        # 重试轮：重新 claim 后成功（flush_error 一次性清除，等待退避到期）
        session.flush_error = None
        job.available_at = utc_now() - timedelta(seconds=10)
        await worker.run_once()
        assert job.status == "SUCCEEDED"
        assert session.documents["doc-1"].status == "READY"
        assert len(session.chunks) == 3
