"""Current index version lifecycle (v0.5 §9): ensure, activate, bind old jobs.

`ensure_current_index` runs before the worker claims any job. It is idempotent
and race-safe:

1. compute the canonical config and its SHA-256 config hash;
2. find or create the BUILDING row (unique config_hash guards concurrent create);
3. ensure the project Qdrant collection (create-if-missing, schema-validated);
4. activate the row only when no other ACTIVE version exists (atomic guard);
5. bind v0.4-era unbound INDEX jobs to the current version;
6. a different-config ACTIVE version is a safe startup error
   (INDEX_CONFIG_CHANGE_REQUIRES_REBUILD) — never auto-rebuild/retire/switch.
"""


from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.indexing.config import (
    EMBEDDING_PROVIDER,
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
from app.repositories.index_version_repository import IndexVersionRepository


class IndexConfigChangeError(Exception):
    """Safe startup blocker: a different ACTIVE index config exists."""

    def __init__(self) -> None:
        super().__init__(
            "INDEX_CONFIG_CHANGE_REQUIRES_REBUILD: 当前存在其他 ACTIVE 索引配置，需要明确重建指令"
        )
        self.code = "INDEX_CONFIG_CHANGE_REQUIRES_REBUILD"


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

    @property
    def config_hash(self) -> str:
        return config_hash_of(build_index_config(self._settings))

    async def ensure_current_index(self) -> IndexVersion:
        """Idempotent ensure + activate + bind; raises on any mismatch."""
        config = build_index_config(self._settings)
        config_hash = config_hash_of(config)

        # 不同配置的 ACTIVE 版本：安全停止，不自动重建
        active = await self._repo.get_active()
        if active is not None and active.config_hash != config_hash:
            raise IndexConfigChangeError()

        version = await self._repo.get_by_config_hash(config_hash)
        if version is None:
            try:
                version = await self._repo.create_building(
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
                    config_json=config,
                    config_hash=config_hash,
                )
            except IntegrityError:
                # 并发重复创建：回滚后复用已有行
                await self._session.rollback()
                version = await self._repo.get_by_config_hash(config_hash)
                if version is None:
                    raise

        # 确保 Qdrant Collection（缺失创建、同 schema 复用、不同 schema 拒绝）
        try:
            await self._store.ensure_collection()
        except QdrantIndexError:
            raise

        # 激活：仅当没有其他 ACTIVE 时生效（原子保护），随后绑定未绑定任务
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

    async def known_collections(self) -> list[str]:
        return await self._repo.list_collection_names()
