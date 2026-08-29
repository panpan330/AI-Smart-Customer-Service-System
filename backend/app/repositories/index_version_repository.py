"""index_versions data access: lookup, guarded activation, unbound job binding.

v0.6 adds the controlled v0.5 -> v0.6 hybrid rebuild: legacy INDEX job
rebinding and the atomic ACTIVE switch (retire old, activate target, switch
documents) all happen inside the caller's single transaction.
"""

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

_REBIND_LEGACY_JOBS_SQL = """
UPDATE document_jobs j
JOIN documents d ON d.id = j.document_id
SET j.target_index_version_id = :target_version_id
WHERE j.operation = 'INDEX'
  AND j.status IN ('PENDING', 'RETRY_WAIT')
  AND (j.target_index_version_id IS NULL OR j.target_index_version_id = :old_version_id)
  AND d.status = 'PROCESSING'
  AND NOT EXISTS (
    SELECT 1 FROM (
      SELECT j2.document_id
      FROM document_jobs j2
      WHERE j2.target_index_version_id = :target_version_id
        AND j2.status IN ('PENDING', 'RUNNING', 'RETRY_WAIT')
    ) active_target
    WHERE active_target.document_id = j.document_id
  )
"""

_SWITCH_DOCUMENTS_SQL = """
UPDATE documents d
JOIN (
    SELECT document_id, COUNT(*) AS cnt
    FROM document_chunks
    WHERE index_version_id = :version_id
    GROUP BY document_id
) c ON c.document_id = d.id
JOIN (
    SELECT document_id, MAX(finished_at) AS finished_at
    FROM document_jobs
    WHERE target_index_version_id = :version_id
      AND operation = 'INDEX'
      AND status = 'SUCCEEDED'
    GROUP BY document_id
) j ON j.document_id = d.id
SET d.active_index_version_id = :version_id,
    d.chunk_count = c.cnt,
    d.indexed_at = COALESCE(j.finished_at, :now),
    d.parser_version = :parser_version,
    d.status = 'READY',
    d.failure_stage = NULL,
    d.error_code = NULL,
    d.error_message = NULL,
    d.updated_at = :now
WHERE d.status IN ('READY', 'PROCESSING')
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

    async def get(self, version_id: str) -> IndexVersion | None:
        return await self._session.get(IndexVersion, version_id)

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

    async def retire_version(self, version_id: str) -> bool:
        """Retire one ACTIVE version; only the exact ACTIVE row matches."""
        result = await self._session.execute(
            update(IndexVersion)
            .where(
                IndexVersion.id == version_id,
                IndexVersion.status == "ACTIVE",
            )
            .values(status="RETIRED")
        )
        await self._session.flush()
        return (int(getattr(result, "rowcount", 0) or 0)) > 0

    async def switch_documents_to_version(
        self,
        version_id: str,
        *,
        now: datetime,
        parser_version: str,
    ) -> int:
        """Atomically point READY/PROCESSING docs with target chunks at the
        new ACTIVE version; deleting/deleted docs are never switched back."""
        result = await self._session.execute(
            text(_SWITCH_DOCUMENTS_SQL),
            {
                "version_id": version_id,
                "now": now,
                "parser_version": parser_version,
            },
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def bind_unbound_index_jobs(self, version_id: str) -> int:
        """Bind v0.4-era unbound INDEX jobs to the current version (atomic)."""
        result = await self._session.execute(
            text(_BIND_UNBOUND_JOBS_SQL), {"version_id": version_id}
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def rebind_legacy_index_jobs(
        self, target_version_id: str, old_version_id: str | None
    ) -> int:
        """Atomically rebind legal PROCESSING INDEX jobs to the BUILDING hybrid.

        Only PENDING/RETRY_WAIT INDEX jobs targeting null or the old ACTIVE
        version are rebound; RUNNING/terminal jobs, DELETE/OCR operations and
        deleting/deleted documents are never touched. A document that already
        has an active hybrid-target job is skipped.
        """
        result = await self._session.execute(
            text(_REBIND_LEGACY_JOBS_SQL),
            {
                "target_version_id": target_version_id,
                "old_version_id": old_version_id,
            },
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def list_collection_names(self) -> list[str]:
        """All known project collections (for precise delete fan-out)."""
        stmt = select(IndexVersion.qdrant_collection).distinct()
        result = await self._session.execute(stmt)
        return [name for (name,) in result.all() if name]
