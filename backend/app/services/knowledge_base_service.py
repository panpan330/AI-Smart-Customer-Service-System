"""Knowledge base use cases: create, list, detail, patch."""

from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    KnowledgeBaseAlreadyExistsError,
    KnowledgeBaseNotFoundError,
)
from app.repositories.knowledge_base_repository import KnowledgeBaseRepository
from app.schemas.knowledge_base import (
    KnowledgeBaseOut,
    build_knowledge_base_out,
)

_NAME_UNIQUE_MARKER = "uk_knowledge_bases_name"


def _is_name_duplicate(exc: IntegrityError) -> bool:
    orig = exc.orig
    if orig is None:
        return False
    message = str(orig).lower()
    return ("1062" in message or "duplicate" in message) and (
        _NAME_UNIQUE_MARKER in message
    )


class KnowledgeBaseService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = KnowledgeBaseRepository(session)
        self._session = session

    async def create(
        self,
        *,
        created_by: str,
        name: str,
        description: str,
        routing_keywords: list[str],
    ) -> KnowledgeBaseOut:
        try:
            kb = await self._repo.create(
                name=name,
                description=description,
                routing_keywords=routing_keywords,
                created_by=created_by,
            )
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            if _is_name_duplicate(exc):
                raise KnowledgeBaseAlreadyExistsError() from exc
            raise
        await self._session.commit()
        return build_knowledge_base_out(
            id=kb.id,
            name=kb.name,
            description=kb.description,
            routing_keywords=kb.routing_keywords or [],
            status=kb.status,
            document_count=0,
            ready_document_count=0,
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )

    async def list_knowledge_bases(
        self, page: int, page_size: int, status: str | None
    ) -> tuple[list[KnowledgeBaseOut], dict[str, Any]]:
        total = await self._repo.count(status)
        kbs = await self._repo.list_page(status, page_size, (page - 1) * page_size)
        counts = await self._repo.counts_for([kb.id for kb in kbs])
        items = [
            build_knowledge_base_out(
                id=kb.id,
                name=kb.name,
                description=kb.description,
                routing_keywords=kb.routing_keywords or [],
                status=kb.status,
                document_count=counts.get(kb.id, (0, 0))[0],
                ready_document_count=counts.get(kb.id, (0, 0))[1],
                created_at=kb.created_at,
                updated_at=kb.updated_at,
            )
            for kb in kbs
        ]
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        meta = {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
        }
        return items, meta

    async def get(self, knowledge_base_id: str) -> KnowledgeBaseOut:
        kb = await self._repo.get(knowledge_base_id)
        if kb is None:
            raise KnowledgeBaseNotFoundError()
        total, ready = await self._repo.count_documents(knowledge_base_id)
        return build_knowledge_base_out(
            id=kb.id,
            name=kb.name,
            description=kb.description,
            routing_keywords=kb.routing_keywords or [],
            status=kb.status,
            document_count=total,
            ready_document_count=ready,
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )

    async def update(
        self,
        knowledge_base_id: str,
        *,
        name: str | None,
        description: str | None,
        routing_keywords: list[str] | None,
        status: str | None,
    ) -> KnowledgeBaseOut:
        kb = await self._repo.lock(knowledge_base_id)
        if kb is None:
            await self._session.rollback()
            raise KnowledgeBaseNotFoundError()
        try:
            if name is not None:
                kb.name = name
            if description is not None:
                kb.description = description
            if routing_keywords is not None:
                kb.routing_keywords = routing_keywords
            if status is not None:
                kb.status = status.upper()
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            if _is_name_duplicate(exc):
                raise KnowledgeBaseAlreadyExistsError() from exc
            raise
        await self._session.commit()
        total, ready = await self._repo.count_documents(knowledge_base_id)
        return build_knowledge_base_out(
            id=kb.id,
            name=kb.name,
            description=kb.description,
            routing_keywords=kb.routing_keywords or [],
            status=kb.status,
            document_count=total,
            ready_document_count=ready,
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )
