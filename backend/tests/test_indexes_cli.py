"""Local index CLI tests: read-only status and precise retry-failed."""


from app.cli.indexes import _retry_failed, _status, main
from app.db.models.document import Document
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import DocumentJob
from app.db.models.index_version import IndexVersion
from app.db.models.knowledge_base import KnowledgeBase
from app.db.models.user import utc_now
from tests.fake_admin_session import FakeSession, make_admin_user


def _version(session, version_id="new-1", status="BUILDING", sparse="QDRANT_BM25") -> None:
    session.index_versions[version_id] = IndexVersion(
        id=version_id,
        version_name="hybrid-qwen3-7-bm25-abc",
        qdrant_collection="c",
        status=status,
        embedding_provider="dashscope",
        embedding_model="qwen3.7-text-embedding",
        embedding_dimensions=1024,
        chunk_strategy="structure-recursive",
        chunk_strategy_version="1",
        chunk_size=500,
        chunk_overlap=100,
        sparse_algorithm=sparse,
        sparse_tokenizer="multilingual",
        config_json={},
        config_hash="0" * 64,
    )


def _doc(session, doc_id="doc-1", status="READY") -> None:
    admin = make_admin_user()
    session.users[admin.id] = admin
    kb = KnowledgeBase(
        id="kb-1",
        name="库",
        description="",
        routing_keywords=[],
        status="ACTIVE",
        created_by=admin.id,
    )
    session.knowledge_bases[kb.id] = kb
    session.documents[doc_id] = Document(
        id=doc_id,
        knowledge_base_id=kb.id,
        uploaded_by=admin.id,
        original_name="a.txt",
        file_extension=".txt",
        mime_type="text/plain",
        file_size=4,
        storage_key="k",
        content_hash="h" * 64,
        status=status,
        chunk_count=0,
        created_at=utc_now(),
        updated_at=utc_now(),
    )


def _job(session, job_id, doc_id, *, target="new-1", status="FAILED", op="INDEX") -> DocumentJob:
    job = DocumentJob(
        id=job_id,
        document_id=doc_id,
        target_index_version_id=target,
        operation=op,
        status=status,
        idempotency_key=f"key-{job_id}",
        attempt_count=3,
        max_attempts=3,
        available_at=utc_now(),
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    job.lease_owner = "w1"
    job.lease_expires_at = utc_now()
    job.last_error_code = "PARSE"
    job.last_error_message = "解析失败"
    job.finished_at = utc_now()
    session.jobs[job.id] = job
    return job


class TestStatus:
    async def test_status_read_only_with_counts(self, capsys, monkeypatch):
        session = FakeSession()
        _version(session, "v1", status="ACTIVE")
        _doc(session)
        session.chunks["c1"] = DocumentChunk(
            id="c1",
            document_id="doc-1",
            index_version_id="v1",
            chunk_index=0,
            content="c",
            content_hash="h" * 64,
            char_count=1,
            metadata_json={},
        )
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        code = await _status()
        out = capsys.readouterr().out
        assert code == 0
        assert "index v1" in out
        assert "status=ACTIVE" in out
        assert "sparse=QDRANT_BM25" in out
        assert "chunks=1" in out
        assert "old_dense" not in out  # 不输出 Collection 真名

    async def test_status_none(self, capsys, monkeypatch):
        session = FakeSession()
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        code = await _status()
        assert code == 0
        assert "indexes: none" in capsys.readouterr().out


class TestRetryFailed:
    async def test_invalid_uuid_no_write(self, capsys):
        assert main(["retry-failed", "--version-id", "not-a-uuid"]) == 2
        assert "INVALID_UUID" in capsys.readouterr().out

    async def test_unknown_version_no_write(self, capsys, monkeypatch):
        session = FakeSession()
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        code = await _retry_failed("00000000-0000-0000-0000-000000000000")
        assert code == 1
        assert "NOT_FOUND" in capsys.readouterr().out

    async def test_non_building_or_non_hybrid_rejected(self, capsys, monkeypatch):
        session = FakeSession()
        _version(session, "v1", status="ACTIVE")
        _version(session, "v2", status="BUILDING", sparse="NONE")
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        assert await _retry_failed("v1") == 1
        assert "NOT_RESETTABLE" in capsys.readouterr().out
        assert await _retry_failed("v2") == 1
        assert "NOT_RESETTABLE" in capsys.readouterr().out
        assert session.jobs == {}

    async def test_resets_only_exact_failed_index_jobs(self, capsys, monkeypatch):
        session = FakeSession()
        _version(session)
        _doc(session)
        failed = _job(session, "job-1", "doc-1", status="FAILED")
        _job(session, "job-2", "doc-1", status="SUCCEEDED")
        _job(session, "job-3", "doc-1", target="other-1", status="FAILED")
        _job(session, "job-4", "doc-1", status="FAILED", op="DELETE")
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        code = await _retry_failed("new-1")
        assert code == 0
        assert failed.status == "PENDING"
        assert failed.attempt_count == 0
        assert failed.lease_owner is None
        assert failed.last_error_code is None
        assert failed.finished_at is None
        assert session.jobs["job-2"].status == "SUCCEEDED"  # 终态不动
        assert session.jobs["job-3"].status == "FAILED"  # 其他版本不动
        assert session.jobs["job-4"].status == "FAILED"  # DELETE 不动
        assert "retried 1 FAILED INDEX job(s)" in capsys.readouterr().out

    async def test_deleting_document_job_not_reset(self, capsys, monkeypatch):
        session = FakeSession()
        _version(session)
        _doc(session, doc_id="doc-1", status="READY")
        _doc(session, doc_id="doc-2", status="DELETING")
        _job(session, "job-1", "doc-1")
        _job(session, "job-2", "doc-2")
        monkeypatch.setattr("app.cli.indexes.get_session_factory", lambda s: _FakeFactory(session))
        await _retry_failed("new-1")
        assert session.jobs["job-1"].status == "PENDING"
        assert session.jobs["job-2"].status == "FAILED"  # 删除中文档不动


class _FakeFactory:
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
