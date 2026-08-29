"""Document data access: list/detail/lock, recent job and per-document queries."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document import Document
from app.db.models.document_job import DocumentJob


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, document_id: str) -> Document | None:
        return await self._session.get(Document, document_id)

    async def lock(self, document_id: str) -> Document | None:
        stmt = select(Document).where(Document.id == document_id).with_for_update()
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_active_hash(
        self, knowledge_base_id: str, content_hash: str
    ) -> Document | None:
        stmt = select(Document).where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.active_content_hash == content_hash,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def count(
        self, knowledge_base_id: str, status: str | None
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(Document)
            .where(Document.knowledge_base_id == knowledge_base_id)
        )
        if status is not None:
            stmt = stmt.where(Document.status == status)
        else:
            stmt = stmt.where(Document.status != "DELETED")
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_page(
        self,
        knowledge_base_id: str,
        status: str | None,
        limit: int,
        offset: int,
    ) -> list[Document]:
        stmt = (
            select(Document)
            .where(Document.knowledge_base_id == knowledge_base_id)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            stmt = stmt.where(Document.status == status)
        else:
            stmt = stmt.where(Document.status != "DELETED")
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def recent_job(self, document_id: str) -> DocumentJob | None:
        stmt = (
            select(DocumentJob)
            .where(DocumentJob.document_id == document_id)
            .order_by(DocumentJob.created_at.desc(), DocumentJob.id.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        document_id: str,
        knowledge_base_id: str,
        uploaded_by: str,
        original_name: str,
        file_extension: str,
        mime_type: str,
        file_size: int,
        storage_key: str,
        content_hash: str,
    ) -> Document:
        doc = Document(
            id=document_id,
            knowledge_base_id=knowledge_base_id,
            uploaded_by=uploaded_by,
            original_name=original_name,
            file_extension=file_extension,
            mime_type=mime_type,
            file_size=file_size,
            storage_key=storage_key,
            content_hash=content_hash,
            status="PROCESSING",
            chunk_count=0,
        )
        self._session.add(doc)
        await self._session.flush()
        return doc

    async def update_fields(self, doc: Document, **fields: object) -> None:
        for key, value in fields.items():
            setattr(doc, key, value)
        await self._session.flush()
