"""index_versions data access: lookup, guarded activation, unbound job binding."""

from datetime import datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.index_version import IndexVersion

_BIND_UNBOUND_JOBS_SQL = """
UPDATE document_jobs j
JOIN documents d ON d.id = j.document_id
SET j.target_index_version_id = :version_id
WHERE j.operation = 'INDEX'
  AND j.target_index_version_id IS NULL
  AND j.status IN ('PENDING', 'RETRY_WAIT')
  AND d.status = 'PROCESSING'
"""


class IndexVersionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_config_hash(self, config_hash: str) -> IndexVersion | None:
        stmt = select(IndexVersion).where(IndexVersion.config_hash == config_hash)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active(self) -> IndexVersion | None:
        stmt = select(IndexVersion).where(IndexVersion.status == "ACTIVE")
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def lock_version(self, version_id: str) -> IndexVersion | None:
        stmt = (
            select(IndexVersion)
            .where(IndexVersion.id == version_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_building(
        self,
        *,
        version_name: str,
        qdrant_collection: str,
        embedding_provider: str,
        embedding_model: str,
        embedding_dimensions: int,
        chunk_strategy: str,
        chunk_strategy_version: str,
        chunk_size: int,
        chunk_overlap: int,
        sparse_algorithm: str,
        sparse_tokenizer: str,
        config_json: dict[str, Any],
        config_hash: str,
    ) -> IndexVersion:
        version = IndexVersion(
            version_name=version_name,
            qdrant_collection=qdrant_collection,
            status="BUILDING",
            embedding_provider=embedding_provider,
            embedding_model=embedding_model,
            embedding_dimensions=embedding_dimensions,
            chunk_strategy=chunk_strategy,
            chunk_strategy_version=chunk_strategy_version,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            sparse_algorithm=sparse_algorithm,
            sparse_tokenizer=sparse_tokenizer,
            config_json=config_json,
            config_hash=config_hash,
        )
        self._session.add(version)
        await self._session.flush()
        return version

    async def activate_guarded(self, version_id: str, now: datetime) -> bool:
        """Activate only when no other ACTIVE version exists; atomic guard.

        MySQL forbids selecting from the UPDATE target table directly in a
        subquery (error 1093), so the ACTIVE-id scan is wrapped in a derived
        table.
        """
        active_ids = (
            select(IndexVersion.id).where(IndexVersion.status == "ACTIVE").subquery()
        )
        result = await self._session.execute(
            update(IndexVersion)
            .where(
                IndexVersion.id == version_id,
                IndexVersion.status.in_(("BUILDING", "RETIRED", "FAILED")),
                ~IndexVersion.id.in_(select(active_ids.c.id)),
            )
            .values(status="ACTIVE", activated_at=now)
        )
        await self._session.flush()
        return (int(getattr(result, "rowcount", 0) or 0)) > 0

    async def bind_unbound_index_jobs(self, version_id: str) -> int:
        """Bind v0.4-era unbound INDEX jobs to the current version (atomic)."""
        result = await self._session.execute(
            text(_BIND_UNBOUND_JOBS_SQL), {"version_id": version_id}
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def list_collection_names(self) -> list[str]:
        """All known project collections (for precise delete fan-out)."""
        stmt = select(IndexVersion.qdrant_collection).distinct()
        result = await self._session.execute(stmt)
        return [name for (name,) in result.all() if name]
