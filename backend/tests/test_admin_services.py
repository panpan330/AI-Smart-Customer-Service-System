"""KnowledgeBaseService and DocumentService tests with fake session + real temp storage."""


import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import (
    DocumentNotFoundError,
    DocumentNotRetryableError,
    DuplicateDocumentError,
    InvalidResourceStateError,
    KnowledgeBaseAlreadyExistsError,
    KnowledgeBaseNotFoundError,
)
from app.services.document_service import DocumentService
from app.services.knowledge_base_service import KnowledgeBaseService
from app.storage.local_document_storage import LocalDocumentStorage, storage_key_for
from tests.fake_admin_session import FakeSession, make_admin_user


class FakeFactory:
    def __init__(self) -> None:
        self.session = FakeSession()

    def __call__(self):
        return _Ctx(self.session)


class _Ctx:
    def __init__(self, session) -> None:
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return False


def _kb_service(session: FakeSession) -> KnowledgeBaseService:
    return KnowledgeBaseService(session)  # type: ignore[arg-type]


def _doc_service(
    session: FakeSession, tmp_path, factory: FakeFactory | None = None
) -> DocumentService:
    storage = LocalDocumentStorage(tmp_path / "storage" / "documents")
    return DocumentService(  # type: ignore[arg-type]
        session,
        storage,
        session_factory=factory or FakeFactory(),
    )


async def _seed_kb(session: FakeSession, admin_id: str, name: str = "售后政策库"):
    svc = _kb_service(session)
    return await svc.create(
        created_by=admin_id,
        name=name,
        description="退换货规则",
        routing_keywords=["退货", "换货"],
    )


class TestKnowledgeBaseService:
    async def test_create_commits(self):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        out = await _seed_kb(session, admin.id)
        assert out.name == "售后政策库"
        assert out.status == "active"
        assert out.document_count == 0
        assert session.committed >= 1

    async def test_name_duplicate_maps_to_409(self):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        await _seed_kb(session, admin.id)
        session.flush_error = IntegrityError(
            "INSERT INTO knowledge_bases",
            {},
            Exception(
                "(1062, \"Duplicate entry '售后政策库' for key "
                "'knowledge_bases.uk_knowledge_bases_name'\")"
            ),
        )
        with pytest.raises(KnowledgeBaseAlreadyExistsError):
            await _seed_kb(session, admin.id)

    async def test_list_order_counts_and_pagination(self):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        first = await _seed_kb(session, admin.id, "A 库")
        second = await _seed_kb(session, admin.id, "B 库")
        items, meta = await _kb_service(session).list_knowledge_bases(1, 20, None)
        assert meta["total"] == 2
        assert meta["total_pages"] == 1
        assert [i.id for i in items] == [second.id, first.id]  # created_at DESC, id DESC
        items2, meta2 = await _kb_service(session).list_knowledge_bases(1, 1, None)
        assert len(items2) == 1
        assert meta2["total_pages"] == 2
        items3, meta3 = await _kb_service(session).list_knowledge_bases(99, 1, None)
        assert items3 == []
        assert meta3["total"] == 2

    async def test_status_filter(self):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        session.knowledge_bases[kb.id].status = "ARCHIVED"
        items, meta = await _kb_service(session).list_knowledge_bases(1, 20, "ACTIVE")
        assert meta["total"] == 0
        items_a, meta_a = await _kb_service(session).list_knowledge_bases(1, 20, "ARCHIVED")
        assert meta_a["total"] == 1

    async def test_get_missing_404(self):
        session = FakeSession()
        with pytest.raises(KnowledgeBaseNotFoundError):
            await _kb_service(session).get("99999999-9999-9999-9999-999999999999")

    async def test_update_keeps_created_by_and_changes_status(self):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        out = await _kb_service(session).update(
            kb.id, name=None, description="新描述", routing_keywords=["退款"], status="archived"
        )
        assert out.status == "archived"
        assert out.description == "新描述"
        assert out.routing_keywords == ["退款"]
        # 重新激活
        out2 = await _kb_service(session).update(
            kb.id, status="active", description=None, name=None, routing_keywords=None
        )
        assert out2.status == "active"


class TestUploadService:
    async def _upload(self, session, svc, kb_id, filename, data, max_bytes=1024 * 1024):
        async def chunks():
            yield data

        return await svc.upload(
            admin_user_id=make_admin_user().id,
            knowledge_base_id=kb_id,
            filename=filename,
            chunks=chunks(),
            max_bytes=max_bytes,
            max_attempts=3,
        )

    async def test_upload_success_creates_doc_and_unbound_job(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        data = "退换货政策\n七天内可退货。".encode()
        resp = await self._upload(session, svc, kb.id, "退换货政策.txt", data)
        assert resp.document.status == "processing"
        assert resp.job.operation == "index"
        assert resp.job.status == "pending"
        doc = session.documents[resp.document.id]
        assert doc.status == "PROCESSING"
        assert doc.content_hash
        assert doc.storage_key == storage_key_for(kb.id, doc.id, ".txt")
        job = session.jobs[resp.job.id]
        assert job.target_index_version_id is None
        assert job.idempotency_key == f"document:{doc.id}:index:unbound:run:1"
        # 正式文件存在且内容一致

        final = (tmp_path / "storage" / "documents" / doc.storage_key).resolve()
        assert final.read_bytes() == data
        # 临时文件已清理
        assert list((tmp_path / "storage" / "documents" / ".tmp").glob("*.tmp")) == []

    async def test_duplicate_content_409(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        data = b"same content"
        await self._upload(session, svc, kb.id, "a.txt", data)
        session.flush_error = IntegrityError(
            "INSERT INTO documents",
            {},
            Exception(
                "(1062, \"Duplicate entry 'x-y' for key "
                "'documents.uk_documents_kb_active_hash'\")"
            ),
        )
        with pytest.raises(DuplicateDocumentError):
            await self._upload(session, svc, kb.id, "b.txt", data)
        assert session.rolled_back >= 1
        # 冲突后临时文件清理
        assert list((tmp_path / "storage" / "documents" / ".tmp").glob("*.tmp")) == []

    async def test_unsupported_extension_415(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        from app.core.errors import UnsupportedFileTypeError

        with pytest.raises(UnsupportedFileTypeError):
            await self._upload(session, svc, kb.id, "scan.zip", b"PK\x03\x04")

    async def test_too_large_413(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        from app.core.errors import FileTooLargeError

        with pytest.raises(FileTooLargeError):
            await self._upload(session, svc, kb.id, "big.txt", b"a" * 100, max_bytes=10)

    async def test_archived_kb_upload_409(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        session.knowledge_bases[kb.id].status = "ARCHIVED"
        svc = _doc_service(session, tmp_path)
        with pytest.raises(InvalidResourceStateError):
            await self._upload(session, svc, kb.id, "x.txt", b"content")

    async def test_missing_kb_404_before_read(self, tmp_path):
        session = FakeSession()
        svc = _doc_service(session, tmp_path)
        with pytest.raises(KnowledgeBaseNotFoundError):
            await self._upload(
                session, svc, "99999999-9999-9999-9999-999999999999", "x.txt", b"data"
            )


    async def test_commit_failure_reconciled_with_new_session(self, tmp_path):
        # commit 抛错后：新 session 复核确认文档未提交 → 清理正式文件并重抛
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        factory = FakeFactory()
        svc = _doc_service(session, tmp_path, factory=factory)

        async def chunks():
            yield b"data"

        class CommitFailure:
            def __init__(self, target) -> None:
                self._target = target

            async def __call__(self):
                await self._target.rollback()
                raise RuntimeError("commit failed")

        real_commit = session.commit
        session.commit = CommitFailure(session)  # type: ignore[assignment]
        with pytest.raises(RuntimeError):
            await svc.upload(
                admin_user_id=admin.id,
                knowledge_base_id=kb.id,
                filename="a.txt",
                chunks=chunks(),
                max_bytes=1024 * 1024,
                max_attempts=3,
            )
        session.commit = real_commit  # type: ignore[assignment]
        # 复核：新 session 未查到文档 → 正式文件被清理（主 session 内存对象不受回滚影响）
        formal = (tmp_path / "storage" / "documents").rglob("*.txt")
        assert list(formal) == []


class TestRetryService:
    async def _seed_failed(self, tmp_path, status="FAILED"):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        resp = await TestUploadService()._upload(session, svc, kb.id, "a.txt", b"data")
        doc = session.documents[resp.document.id]
        job = session.jobs[resp.job.id]
        doc.status = status
        doc.failure_stage = "INDEX"
        job.status = "FAILED"
        return session, svc, doc, job

    async def test_retry_failed_index_creates_new_job(self, tmp_path):
        session, svc, doc, old_job = await self._seed_failed(tmp_path)
        resp = await svc.retry(doc.id, 3)
        assert resp.document.status == "processing"
        assert resp.job.operation == "index"
        new_job = session.jobs[resp.job.id]
        assert new_job.id != old_job.id
        assert new_job.status == "PENDING"
        assert new_job.idempotency_key == f"document:{doc.id}:index:unbound:run:2"
        assert doc.status == "PROCESSING"
        assert doc.error_code is None

    async def test_retry_delete_failed(self, tmp_path):
        session, svc, doc, _ = await self._seed_failed(tmp_path, status="DELETE_FAILED")
        doc.failure_stage = "DELETE"
        resp = await svc.retry(doc.id, 3)
        assert resp.job.operation == "delete"
        assert doc.status == "DELETING"

    async def test_retry_other_status_409(self, tmp_path):
        session, svc, doc, _ = await self._seed_failed(tmp_path, status="PROCESSING")
        with pytest.raises(DocumentNotRetryableError):
            await svc.retry(doc.id, 3)


class TestDeleteService:
    async def _seed_doc(self, tmp_path):
        session = FakeSession()
        admin = make_admin_user()
        session.users[admin.id] = admin
        kb = await _seed_kb(session, admin.id)
        svc = _doc_service(session, tmp_path)
        resp = await TestUploadService()._upload(session, svc, kb.id, "a.txt", b"data")
        doc = session.documents[resp.document.id]
        return session, svc, doc

    async def test_delete_processing_creates_delete_job_and_cancels_pending(self, tmp_path):
        session, svc, doc = await self._seed_doc(tmp_path)
        # 造一个 PENDING INDEX job（未绑定）
        job = session.jobs[next(iter(session.jobs))]
        assert job.status == "PENDING"
        result = await svc.delete(doc.id, 3)
        assert result is not None
        assert result.status == "deleting"
        assert job.status == "CANCELLED"
        assert doc.status == "DELETING"
        delete_jobs = [j for j in session.jobs.values() if j.operation == "DELETE"]
        assert len(delete_jobs) == 1

    async def test_delete_repeat_returns_same_job(self, tmp_path):
        session, svc, doc = await self._seed_doc(tmp_path)
        first = await svc.delete(doc.id, 3)
        second = await svc.delete(doc.id, 3)
        assert first.job_id == second.job_id
        assert len([j for j in session.jobs.values() if j.operation == "DELETE"]) == 1

    async def test_delete_delete_failed_409(self, tmp_path):
        session, svc, doc = await self._seed_doc(tmp_path)
        doc.status = "DELETE_FAILED"
        with pytest.raises(DocumentNotRetryableError):
            await svc.delete(doc.id, 3)

    async def test_delete_deleted_returns_none(self, tmp_path):
        session, svc, doc = await self._seed_doc(tmp_path)
        doc.status = "DELETED"
        assert await svc.delete(doc.id, 3) is None

    async def test_delete_missing_404(self, tmp_path):
        session = FakeSession()
        svc = _doc_service(session, tmp_path)
        with pytest.raises(DocumentNotFoundError):
            await svc.delete("99999999-9999-9999-9999-999999999999", 3)
