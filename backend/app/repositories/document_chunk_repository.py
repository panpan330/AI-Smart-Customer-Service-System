"""Document chunk data access: replace/delete/count/ids for one document+version.

All methods participate in the caller's transaction; the repository never
commits. The worker's final MySQL transaction is the only place chunks are
written for the INDEX saga, keeping MySQL consistent with Qdrant.
"""

from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document import Document
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import DocumentJob


class DocumentChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace_document_chunks(
        self,
        chunks: list[DocumentChunk],
    ) -> None:
        """Delete existing chunks of the same document+version, then insert new.

        Caller must have locked the document row; stable IDs make this
        idempotent across retries.
        """
        if not chunks:
            return
        first = chunks[0]
        await self._session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id == first.document_id,
                DocumentChunk.index_version_id == first.index_version_id,
            )
        )
        self._session.add_all(chunks)
        await self._session.flush()

    async def delete_document_chunks(self, document_id: str) -> int:
        """Delete every chunk of a document across all versions."""
        result = await self._session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        await self._session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    async def count_by_document(
        self, document_id: str, index_version_id: str | None = None
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
        )
        if index_version_id is not None:
            stmt = stmt.where(DocumentChunk.index_version_id == index_version_id)
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def count_by_version(self, index_version_id: str) -> int:
        """Total target-version chunks (activation reconciliation with Qdrant)."""
        stmt = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.index_version_id == index_version_id)
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def count_ready_documents_without_version_chunks(
        self, index_version_id: str
    ) -> int:
        """READY documents that still lack target-version chunks (activation gate)."""
        stmt = (
            select(func.count())
            .select_from(Document)
            .where(
                Document.status == "READY",
                ~exists(
                    select(DocumentChunk.id).where(
                        DocumentChunk.document_id == Document.id,
                        DocumentChunk.index_version_id == index_version_id,
                    )
                ),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def count_processing_succeeded_without_chunks(
        self, index_version_id: str
    ) -> int:
        """PROCESSING docs whose target job SUCCEEDED but chunks are missing.

        Such documents may only become READY through the atomic switch; a
        missing chunk row means the switch must not happen yet.
        """
        stmt = (
            select(func.count())
            .select_from(Document)
            .where(
                Document.status == "PROCESSING",
                exists(
                    select(DocumentJob.id).where(
                        DocumentJob.document_id == Document.id,
                        DocumentJob.target_index_version_id == index_version_id,
                        DocumentJob.operation == "INDEX",
                        DocumentJob.status == "SUCCEEDED",
                    )
                ),
                ~exists(
                    select(DocumentChunk.id).where(
                        DocumentChunk.document_id == Document.id,
                        DocumentChunk.index_version_id == index_version_id,
                    )
                ),
            )
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def stable_ids(
        self, document_id: str, index_version_id: str
    ) -> list[str]:
        """Ordered chunk IDs for reconciliation/tests (by chunk_index)."""
        stmt = (
            select(DocumentChunk.id)
            .where(
                DocumentChunk.document_id == document_id,
                DocumentChunk.index_version_id == index_version_id,
            )
            .order_by(DocumentChunk.chunk_index.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
