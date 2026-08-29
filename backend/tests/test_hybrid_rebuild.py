"""v0.6 controlled hybrid rebuild & guarded activation tests (fake session)."""

from datetime import timedelta

import pytest

from app.ai.indexing.config import (
    build_index_config,
    config_hash_of,
    index_version_name,
)
from app.core.config import Settings
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import DocumentJob
from app.db.models.index_version import IndexVersion
from app.db.models.user import utc_now
from app.services.index_version_service import (
    IndexConfigChangeError,
    IndexRebuildWorkerConflictError,
    IndexVersionService,
)
from tests.fake_admin_session import FakeResult, FakeSession, make_admin_user


def _settings(**kw) -> Settings:
    base = dict(
        qdrant_collection_prefix="ai_customer_service",
        embedding_api_key="sk-test",
        embedding_base_url="https://dashscope.test.invalid/api/v1",
    )
    base.update(kw)
    return Settings(**base)


def _config_hash(settings: Settings) -> str:
    return config_hash_of(build_index_config(settings))


class FakeVectorStore:
    def __init__(self, version_points: int = 0) -> None:
        self.ensured = 0
        self.version_points = version_points

    async def ensure_collection(self) -> None:
        self.ensured += 1

    async def count_version_points(
        self, index_version_id: str, collection_name: str | None = None
    ) -> int:
        return self.version_points


def _legacy_v5_version(
    version_id: str, config_hash: str, *, chunk_size: int = 500, chunk_overlap: int = 100
) -> IndexVersion:
    """A v0.5-era Dense-only ACTIVE version row."""
    return IndexVersion(
        id=version_id,
        version_name="dense-qwen3-7-abcdef123456",
        qdrant_collection="old_dense_collection",
        status="ACTIVE",
        embedding_provider="dashscope",
        embedding_model="qwen3.7-text-embedding",
        embedding_dimensions=1024,
        chunk_strategy="structure-recursive",
        chunk_strategy_version="1",
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        sparse_algorithm="NONE",
        sparse_tokenizer="NONE",
        config_json={},
        config_hash=config_hash,
        activated_at=utc_now(),
    )


def _seed_doc(session, doc_id="doc-1", status="READY", active_version="old-1") -> None:
    from app.db.models.document import Document
    from app.db.models.knowledge_base import KnowledgeBase

    admin = make_admin_user()
    session.users[admin.id] = admin
    kb = KnowledgeBase(
        id="kb-1", name="库", description="描述", routing_keywords=[], created_by=admin.id
    )
    session.knowledge_bases[kb.id] = kb
    doc = Document(
        id=doc_id,
        knowledge_base_id=kb.id,
        uploaded_by=admin.id,
        original_name="a.txt",
        file_extension=".txt",
        mime_type="text/plain",
        file_size=4,
        storage_key="kb-1/doc-1/a.txt",
        content_hash="h" * 64,
        status=status,
        active_index_version_id=active_version,
        chunk_count=0,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.documents[doc.id] = doc


def _seed_job(session, job_id, doc_id, *, target, status="PENDING", op="INDEX"):
    job = DocumentJob(
        id=job_id,
        document_id=doc_id,
        target_index_version_id=target,
        operation=op,
        status=status,
        idempotency_key=f"key-{job_id}",
        attempt_count=0,
        max_attempts=3,
        available_at=utc_now(),
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    session.jobs[job.id] = job
    return job


def _seed_chunk(session, chunk_id, doc_id, version_id) -> None:
    session.chunks[chunk_id] = DocumentChunk(
        id=chunk_id,
        document_id=doc_id,
        index_version_id=version_id,
        chunk_index=0,
        content="c",
        content_hash="h" * 64,
        char_count=1,
        metadata_json={},
    )


class TestHybridRebuild:
    async def test_legacy_v5_upgrade_creates_building_and_reuses(self):
        session = FakeSession()
        settings = _settings()
        h = _config_hash(settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        assert version.status == "BUILDING"  # 旧 ACTIVE 继续服务，不立即激活
        assert version.sparse_algorithm == "QDRANT_BM25"
        assert version.config_hash == h
        assert session.index_versions["old-1"].status == "ACTIVE"
        # 幂等：再次 ensure 复用同一 BUILDING
        second = await svc.ensure_current_index()
        assert second.id == version.id
        assert len(session.index_versions) == 2

    async def test_different_chunk_config_blocks_upgrade(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version(
            "old-1", "0" * 64, chunk_size=400
        )
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        with pytest.raises(IndexConfigChangeError):
            await svc.ensure_current_index()

    async def test_live_running_job_blocks_upgrade(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        job = _seed_job(session, "job-1", "doc-1", target="old-1", status="RUNNING")
        job.lease_owner = "w1"
        job.lease_expires_at = utc_now() + timedelta(seconds=60)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        with pytest.raises(IndexRebuildWorkerConflictError):
            await svc.ensure_current_index()

    async def test_expired_running_job_does_not_block(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        job = _seed_job(session, "job-1", "doc-1", target="old-1", status="RUNNING")
        job.lease_owner = "w1"
        job.lease_expires_at = utc_now() - timedelta(seconds=10)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        assert version.status == "BUILDING"

    async def test_ready_docs_get_rebuild_jobs_without_state_change(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="READY", active_version="old-1")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        rebuild_jobs = [
            j for j in session.jobs.values() if j.target_index_version_id == version.id
        ]
        assert len(rebuild_jobs) == 1
        assert rebuild_jobs[0].operation == "INDEX"
        assert rebuild_jobs[0].status == "PENDING"
        # 幂等：重复 ensure 不重复建 job
        await svc.ensure_current_index()
        rebuild_jobs = [
            j for j in session.jobs.values() if j.target_index_version_id == version.id
        ]
        assert len(rebuild_jobs) == 1
        # READY 文档状态/active/chunk_count 未提前变更
        doc = session.documents["doc-1"]
        assert doc.status == "READY"
        assert doc.active_index_version_id == "old-1"
        assert doc.chunk_count == 0

    async def test_processing_jobs_rebound_to_hybrid(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target="old-1")
        _seed_job(session, "job-2", "doc-1", target=None)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        assert session.jobs["job-1"].target_index_version_id == version.id
        assert session.jobs["job-2"].target_index_version_id == version.id
        assert session.jobs["job-1"].status == "PENDING"

    async def test_running_legacy_job_never_rebound(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        job = _seed_job(session, "job-1", "doc-1", target="old-1", status="RUNNING")
        job.lease_owner = "w1"
        job.lease_expires_at = utc_now()
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        await svc.ensure_current_index()
        assert session.jobs["job-1"].target_index_version_id == "old-1"  # RUNNING 不改绑


class TestGuardedActivation:
    def _ready_building(self, session, settings) -> IndexVersion:
        h = _config_hash(settings)
        version = IndexVersion(
            id="new-1",
            version_name=index_version_name(h),
            qdrant_collection="x_hybrid_" + h[:16],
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
            config_json=build_index_config(settings),
            config_hash=h,
        )
        session.index_versions[version.id] = version
        return version

    async def test_empty_db_activates_immediately(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is True
        assert building.status == "ACTIVE"
        assert building.activated_at is not None
        assert await svc.try_activate_building() is False  # 已是最新 ACTIVE

    async def test_pending_target_job_blocks_activation(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        _seed_doc(session, status="READY", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target=building.id)
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is False
        assert building.status == "BUILDING"

    async def test_failed_target_job_blocks_activation(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        _seed_doc(session, status="READY", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target=building.id, status="FAILED")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is False

    async def test_legacy_unfinished_job_blocks_activation(self):
        session = FakeSession()
        settings = _settings()
        self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target="old-1")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is False

    async def test_missing_chunk_blocks_activation(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="READY", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target=building.id, status="SUCCEEDED")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is False

    async def test_qdrant_count_mismatch_blocks_activation(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="READY", active_version="old-1")
        _seed_job(session, "job-1", "doc-1", target=building.id, status="SUCCEEDED")
        _seed_chunk(session, "c1", "doc-1", building.id)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=2))  # type: ignore[arg-type]
        assert await svc.try_activate_building() is False

    async def test_full_build_switches_atomically(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="READY", active_version="old-1")
        job = _seed_job(session, "job-1", "doc-1", target=building.id, status="SUCCEEDED")
        job.finished_at = utc_now()
        _seed_chunk(session, "c1", "doc-1", building.id)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=1))  # type: ignore[arg-type]
        assert await svc.try_activate_building() is True
        assert session.index_versions["old-1"].status == "RETIRED"
        assert building.status == "ACTIVE"
        assert building.activated_at is not None
        doc = session.documents["doc-1"]
        assert doc.status == "READY"
        assert doc.active_index_version_id == building.id
        assert doc.chunk_count == 1
        assert doc.indexed_at is not None
        actives = [v for v in session.index_versions.values() if v.status == "ACTIVE"]
        assert len(actives) == 1

    async def test_processing_doc_becomes_ready_on_switch(self):
        session = FakeSession()
        settings = _settings()
        building = self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="PROCESSING", active_version="old-1")
        job = _seed_job(session, "job-1", "doc-1", target=building.id, status="SUCCEEDED")
        job.finished_at = utc_now()
        _seed_chunk(session, "c1", "doc-1", building.id)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=1))  # type: ignore[arg-type]
        assert await svc.try_activate_building() is True
        assert session.documents["doc-1"].status == "READY"  # 激活时才变 READY

    async def test_deleting_doc_never_switched_back(self):
        session = FakeSession()
        settings = _settings()
        self._ready_building(session, settings)
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="DELETING", active_version="old-1")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        assert await svc.try_activate_building() is True  # 无 READY 文档可立即激活
        doc = session.documents["doc-1"]
        assert doc.status == "DELETING"  # 删除中文档绝不改回 READY
        assert doc.active_index_version_id == "old-1"

    async def test_rebuild_survives_restart_without_duplicates(self):
        session = FakeSession()
        settings = _settings()
        session.index_versions["old-1"] = _legacy_v5_version("old-1", "0" * 64)
        _seed_doc(session, status="READY", active_version="old-1")
        svc = IndexVersionService(session, settings, FakeVectorStore())  # type: ignore[arg-type]
        version = await svc.ensure_current_index()
        # 模拟重启：新 session 相同状态，BUILDING 行已存在
        session2 = FakeSession()
        session2.index_versions.update(session.index_versions)
        session2.documents.update(session.documents)
        session2.jobs.update(session.jobs)
        svc2 = IndexVersionService(session2, settings, FakeVectorStore())  # type: ignore[arg-type]
        version2 = await svc2.ensure_current_index()
        assert version2.id == version.id
        rebuild_jobs = [
            j
            for j in session2.jobs.values()
            if j.target_index_version_id == version.id
        ]
        assert len(rebuild_jobs) == 1  # 不重复建 job


class SnapshotSession(FakeSession):
    """最小事务快照替身：commit 记录状态基线，rollback 恢复最近基线。

    用于证明激活切换事务的异常回滚会真实恢复版本/文档状态，而不是只
    增加一个无法观察的 rolled_back 计数。
    """

    def __init__(
        self,
        *,
        fail_switch: BaseException | None = None,
        fail_commit: BaseException | None = None,
    ) -> None:
        super().__init__()
        self.fail_switch = fail_switch
        self.fail_commit = fail_commit
        self._baseline: dict | None = None

    def _snapshot(self) -> dict:
        import copy

        return {
            "users": copy.deepcopy(self.users),
            "knowledge_bases": copy.deepcopy(self.knowledge_bases),
            "documents": copy.deepcopy(self.documents),
            "jobs": copy.deepcopy(self.jobs),
            "index_versions": copy.deepcopy(self.index_versions),
            "chunks": copy.deepcopy(self.chunks),
        }

    def _restore(self, baseline: dict) -> None:
        self.users = baseline["users"]
        self.knowledge_bases = baseline["knowledge_bases"]
        self.documents = baseline["documents"]
        self.jobs = baseline["jobs"]
        self.index_versions = baseline["index_versions"]
        self.chunks = baseline["chunks"]

    def begin_snapshot(self) -> None:
        """事务开始点：记录回滚基线（最后一次成功 commit 的状态）。"""
        self._baseline = self._snapshot()

    async def commit(self) -> None:
        if self.fail_commit is not None:
            error = self.fail_commit
            self.fail_commit = None
            raise error
        self._baseline = self._snapshot()
        self.committed += 1

    async def rollback(self) -> None:
        self.rolled_back += 1
        if self._baseline is not None:
            self._restore(self._baseline)

    # 覆写 switch UPDATE 分支：可注入"文档切换阶段"异常（旧版本已退休之后）
    def _update(self, sql: str, params: dict) -> FakeResult:
        if "UPDATE documents" in sql and "active_index_version_id" in sql:
            if self.fail_switch is not None:
                error = self.fail_switch
                self.fail_switch = None
                raise error
        return super()._update(sql, params)


def _activation_ready_session(
    session: FakeSession, settings: Settings
) -> tuple[IndexVersion, IndexVersion]:
    """BUILDING + 旧 ACTIVE + READY 文档（target SUCCEEDED + target Chunk）齐备。"""
    h = _config_hash(settings)
    building = IndexVersion(
        id="new-1",
        version_name=index_version_name(h),
        qdrant_collection="x_hybrid_" + h[:16],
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
        config_json=build_index_config(settings),
        config_hash=h,
    )
    session.index_versions[building.id] = building
    old = _legacy_v5_version("old-1", "0" * 64)
    session.index_versions[old.id] = old
    _seed_doc(session, status="READY", active_version="old-1")
    job = _seed_job(session, "job-1", "doc-1", target=building.id, status="SUCCEEDED")
    job.finished_at = utc_now()
    _seed_chunk(session, "c1", "doc-1", building.id)
    return building, old


class TestActivationTransactionRollback:
    async def test_switch_exception_rolls_back_fully(self):
        """文档切换阶段异常：回滚后旧 ACTIVE/文档状态完整恢复，异常不被吞掉。"""
        from sqlalchemy.exc import OperationalError

        settings = _settings()
        session = SnapshotSession(
            fail_switch=OperationalError("stmt", {}, Exception("switch failed"))
        )
        building, old = _activation_ready_session(session, settings)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=1))  # type: ignore[arg-type]
        session.begin_snapshot()
        with pytest.raises(OperationalError):
            await svc.try_activate_building()
        assert session.rolled_back >= 1  # rollback 被调用
        # 回滚后状态完整恢复：旧版本 ACTIVE、新版本 BUILDING、文档指向旧版本
        assert session.index_versions[old.id].status == "ACTIVE"
        assert session.index_versions[building.id].status == "BUILDING"
        assert session.documents["doc-1"].active_index_version_id == "old-1"
        assert session.documents["doc-1"].status == "READY"
        actives = [
            v for v in session.index_versions.values() if v.status == "ACTIVE"
        ]
        assert len(actives) == 1  # 不出现两个 ACTIVE
        assert session.committed == 0  # 切换事务从未提交

    async def test_commit_exception_rolls_back_fully(self):
        """commit 阶段异常：旧 ACTIVE 已退休后回滚，状态完整恢复。"""
        from sqlalchemy.exc import OperationalError

        settings = _settings()
        session = SnapshotSession(
            fail_commit=OperationalError("stmt", {}, Exception("commit failed"))
        )
        building, old = _activation_ready_session(session, settings)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=1))  # type: ignore[arg-type]
        session.begin_snapshot()
        with pytest.raises(OperationalError):
            await svc.try_activate_building()
        assert session.rolled_back >= 1
        assert session.index_versions[old.id].status == "ACTIVE"
        assert session.index_versions[building.id].status == "BUILDING"
        assert session.documents["doc-1"].active_index_version_id == "old-1"
        assert session.documents["doc-1"].chunk_count == 0  # chunk_count 未切换
        actives = [
            v for v in session.index_versions.values() if v.status == "ACTIVE"
        ]
        assert len(actives) == 1
        assert session.committed == 0

    async def test_success_after_rollback_retries_and_switches(self):
        """回滚后状态可再次激活：异常被真正恢复，不残留半提交状态。"""
        from sqlalchemy.exc import OperationalError

        settings = _settings()
        session = SnapshotSession(
            fail_commit=OperationalError("stmt", {}, Exception("commit failed"))
        )
        building, old = _activation_ready_session(session, settings)
        svc = IndexVersionService(session, settings, FakeVectorStore(version_points=1))  # type: ignore[arg-type]
        session.begin_snapshot()
        with pytest.raises(OperationalError):
            await svc.try_activate_building()
        # 重试轮（故障已消费）：对账 + 激活应成功
        assert await svc.try_activate_building() is True
        assert session.index_versions[old.id].status == "RETIRED"
        assert session.index_versions[building.id].status == "ACTIVE"
        assert session.documents["doc-1"].active_index_version_id == "new-1"
        actives = [
            v for v in session.index_versions.values() if v.status == "ACTIVE"
        ]
        assert len(actives) == 1
