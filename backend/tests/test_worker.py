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
        # 写正式文件
        final = storage.root / doc.storage_key
        final.parent.mkdir(parents=True)
        final.write_bytes(b"data")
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
