"""Current index version lifecycle (v0.6 §4): ensure, hybrid rebuild, guarded switch.

`ensure_current_index` runs before the worker claims any job and is
idempotent and race-safe:

- no ACTIVE version: create/find the BUILDING row, ensure the hybrid Qdrant
  collection, guard-activate, bind unbound v0.4-era jobs (fresh install);
- ACTIVE with the current config: reuse it (idempotent);
- ACTIVE with a different config: only the v0.5 -> v0.6 upgrade is allowed —
  the old ACTIVE keeps serving while a BUILDING hybrid version is created,
  the hybrid collection is ensured, legacy INDEX jobs are atomically rebound
  and rebuild jobs are created for every READY document that lacks target
  chunks. Any other config difference is a safe
  INDEX_CONFIG_CHANGE_REQUIRES_REBUILD error. A live RUNNING job on the old
  ACTIVE is an INDEX_REBUILD_WORKER_CONFLICT.

`try_activate_building` runs every worker round: it reconciles the BUILDING
version (no unfinished target jobs, no unfinished legacy jobs, every READY
document has target chunks, every succeeded PROCESSING document has target
chunks, MySQL chunk count equals the exact Qdrant point count) and then, in a
single MySQL transaction, retires the old ACTIVE, activates the target and
switches the documents. Any failure keeps the old ACTIVE serving; at most one
ACTIVE exists at any time.
"""

import logging
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.indexing.config import (
    EMBEDDING_PROVIDER,
    PARSER_VERSION,
    SPARSE_ALGORITHM,
    SPARSE_TOKENIZER,
    build_index_config,
    config_hash_of,
    index_version_name,
    qdrant_collection_name,
)
from app.ai.providers.vector_store import QdrantIndexError, QdrantVectorStore
from app.core.config import Settings
from app.db.models.index_version import IndexVersion
from app.db.models.user import utc_now
from app.repositories.document_chunk_repository import DocumentChunkRepository
from app.repositories.document_job_repository import DocumentJobRepository
from app.repositories.index_version_repository import IndexVersionRepository

logger = logging.getLogger(__name__)

_LEGACY_SPARSE_ALGORITHM = "NONE"
_LEGACY_SPARSE_TOKENIZER = "NONE"


class IndexConfigChangeError(Exception):
    """Safe startup blocker: a different ACTIVE index config exists."""

    def __init__(self) -> None:
        super().__init__(
            "INDEX_CONFIG_CHANGE_REQUIRES_REBUILD: 当前存在其他 ACTIVE 索引配置，需要明确重建指令"
        )
        self.code = "INDEX_CONFIG_CHANGE_REQUIRES_REBUILD"


class IndexRebuildWorkerConflictError(Exception):
    """Safe startup blocker: the old ACTIVE still has live RUNNING INDEX jobs."""

    def __init__(self) -> None:
        super().__init__(
            "INDEX_REBUILD_WORKER_CONFLICT: 旧索引版本仍有租约未过期的运行中任务，不能并行改写"
        )
        self.code = "INDEX_REBUILD_WORKER_CONFLICT"


class IndexVersionService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        vector_store: QdrantVectorStore,
    ) -> None:
        self._session = session
        self._settings = settings
        self._store = vector_store
        self._repo = IndexVersionRepository(session)
        self._job_repo = DocumentJobRepository(session)
        self._chunk_repo = DocumentChunkRepository(session)

    @property
    def config_hash(self) -> str:
        return config_hash_of(build_index_config(self._settings))

    async def ensure_current_index(self) -> IndexVersion:
        """Idempotent ensure; fresh install, reuse or the guarded v0.5 -> v0.6 rebuild."""
        config = build_index_config(self._settings)
        config_hash = config_hash_of(config)

        active = await self._repo.get_active()
        if active is None:
            return await self._ensure_fresh(config, config_hash)
        if active.config_hash == config_hash:
            # 幂等复用：每轮验证 Collection 并绑定未绑定任务
            await self._store.ensure_collection()
            await self._repo.bind_unbound_index_jobs(active.id)
            await self._session.commit()
            return active
        if not self._is_legacy_v5_upgrade(active, config):
            raise IndexConfigChangeError()
        return await self._ensure_hybrid_rebuild(active, config, config_hash)

    # ---- upgrade decision ----

    @staticmethod
    def _is_legacy_v5_upgrade(
        active: IndexVersion, config: dict[str, Any]
    ) -> bool:
        """Only the v0.5 Dense-only -> v0.6 hybrid upgrade is auto-rebuildable."""
        return (
            active.embedding_provider == config["embedding_provider"]
            and active.embedding_model == config["embedding_model"]
            and active.embedding_dimensions == config["embedding_dimensions"]
            and active.chunk_strategy == config["chunk_strategy"]
            and active.chunk_strategy_version == config["chunk_strategy_version"]
            and active.chunk_size == config["chunk_target_chars"]
            and active.chunk_overlap == config["chunk_overlap_chars"]
            and active.sparse_algorithm == _LEGACY_SPARSE_ALGORITHM
            and active.sparse_tokenizer == _LEGACY_SPARSE_TOKENIZER
        )

    # ---- paths ----

    async def _ensure_fresh(
        self, config: dict[str, Any], config_hash: str
    ) -> IndexVersion:
        version = await self._get_or_create_building(config, config_hash)
        await self._store.ensure_collection()
        if version.status != "ACTIVE":
            now = utc_now()
            activated = await self._repo.activate_guarded(version.id, now)
            if not activated:
                await self._session.rollback()
                re_read = await self._repo.get_by_config_hash(config_hash)
                if re_read is not None and re_read.status == "ACTIVE":
                    version = re_read
                else:
                    raise IndexConfigChangeError()
        await self._repo.bind_unbound_index_jobs(version.id)
        await self._session.commit()
        return version

    async def _ensure_hybrid_rebuild(
        self,
        old_active: IndexVersion,
        config: dict[str, Any],
        config_hash: str,
    ) -> IndexVersion:
        """Keep the old ACTIVE serving; create/continue the BUILDING hybrid."""
        version = await self._get_or_create_building(config, config_hash)
        await self._store.ensure_collection()

        # 旧任务收敛：租约未过期的 RUNNING 任务阻塞迁移
        if await self._job_repo.has_live_running_index_jobs(
            old_active.id, utc_now()
        ):
            raise IndexRebuildWorkerConflictError()

        # 原子改绑合法 PROCESSING 任务到 hybrid，再为 READY 文档创建重建任务
        await self._repo.rebind_legacy_index_jobs(version.id, old_active.id)
        now = utc_now()
        await self._job_repo.create_rebuild_jobs(
            version.id,
            max_attempts=self._settings.document_job_max_attempts,
            available_at=now,
            now=now,
        )
        await self._session.commit()
        return version

    async def _get_or_create_building(
        self, config: dict[str, Any], config_hash: str
    ) -> IndexVersion:
        version = await self._repo.get_by_config_hash(config_hash)
        if version is not None:
            return version
        try:
            return await self._repo.create_building(
                version_name=index_version_name(config_hash),
                qdrant_collection=qdrant_collection_name(
                    self._settings.qdrant_collection_prefix, config_hash
                ),
                embedding_provider=EMBEDDING_PROVIDER,
                embedding_model=str(config["embedding_model"]),
                embedding_dimensions=int(config["embedding_dimensions"]),
                chunk_strategy=str(config["chunk_strategy"]),
                chunk_strategy_version=str(config["chunk_strategy_version"]),
                chunk_size=int(config["chunk_target_chars"]),
                chunk_overlap=int(config["chunk_overlap_chars"]),
                sparse_algorithm=SPARSE_ALGORITHM,
                sparse_tokenizer=SPARSE_TOKENIZER,
                config_json=dict(config),
                config_hash=config_hash,
            )
        except IntegrityError:
            # 并发重复创建：回滚后复用已有行
            await self._session.rollback()
            version = await self._repo.get_by_config_hash(config_hash)
            if version is None:
                raise
            return version

    # ---- guarded activation ----

    async def try_activate_building(self) -> bool:
        """Reconcile the current BUILDING hybrid and switch atomically if ready."""
        config = build_index_config(self._settings)
        config_hash = config_hash_of(config)
        active = await self._repo.get_active()
        if active is not None and active.config_hash == config_hash:
            return False  # 已经是当前 ACTIVE
        building = await self._repo.get_by_config_hash(config_hash)
        if building is None or building.status != "BUILDING":
            return False
        if not await self._reconciliation_ok(building, active):
            return False
        return await self._activate_switch(building, active)

    async def _reconciliation_ok(
        self, building: IndexVersion, active: IndexVersion | None
    ) -> bool:
        """Every activation gate must pass; a retryable dependency failure defers."""
        try:
            await self._store.ensure_collection()
            if (
                await self._job_repo.count_unfinished_index_jobs(
                    building.id, include_failed=True
                )
                > 0
            ):
                return False
            if active is not None and (
                await self._job_repo.count_unfinished_legacy_index_jobs(active.id)
                > 0
            ):
                return False
            if (
                await self._chunk_repo.count_ready_documents_without_version_chunks(
                    building.id
                )
                > 0
            ):
                return False
            if (
                await self._chunk_repo.count_processing_succeeded_without_chunks(
                    building.id
                )
                > 0
            ):
                return False
            mysql_count = await self._chunk_repo.count_by_version(building.id)
            qdrant_count = await self._store.count_version_points(building.id)
            if mysql_count != qdrant_count:
                logger.info(
                    "activation reconcile deferred: mysql_chunks=%s qdrant_points=%s",
                    mysql_count,
                    qdrant_count,
                )
                return False
        except QdrantIndexError as exc:
            if exc.retryable:
                logger.warning(
                    "activation reconcile deferred: code=%s", exc.code
                )
                return False
            await self._session.rollback()
            raise
        return True

    async def _activate_switch(
        self, building: IndexVersion, active: IndexVersion | None
    ) -> bool:
        """Single transaction: retire old ACTIVE, activate target, switch docs.

        Versions are re-locked and the critical conditions re-checked inside
        the transaction; any mismatch rolls the whole switch back and the old
        ACTIVE keeps serving.
        """
        now = utc_now()
        locked_building = await self._repo.lock_version(building.id)
        if locked_building is None or locked_building.status != "BUILDING":
            await self._session.rollback()
            return False
        locked_active: IndexVersion | None = None
        if active is not None:
            locked_active = await self._repo.lock_version(active.id)
            if locked_active is None or locked_active.status != "ACTIVE":
                await self._session.rollback()
                return False
        if (
            await self._job_repo.count_unfinished_index_jobs(
                building.id, include_failed=True
            )
            > 0
        ):
            await self._session.rollback()
            return False
        if locked_active is not None and (
            await self._job_repo.count_unfinished_legacy_index_jobs(
                locked_active.id
            )
            > 0
        ):
            await self._session.rollback()
            return False

        if locked_active is not None:
            if not await self._repo.retire_version(locked_active.id):
                await self._session.rollback()
                return False
        try:
            if not await self._repo.activate_guarded(building.id, now):
                await self._session.rollback()
                return False
            await self._repo.switch_documents_to_version(
                building.id, now=now, parser_version=PARSER_VERSION
            )
            await self._session.commit()
        except Exception:
            # 切换事务异常：回滚整个切换（旧版本/文档状态恢复），不吞错
            await self._session.rollback()
            raise
        logger.info("index version switched: target=%s", building.id)
        return True

    async def known_collections(self) -> list[str]:
        return await self._repo.list_collection_names()
