"""Knowledge base data access with aggregate document counts (no N+1)."""

from collections.abc import Sequence

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document import Document, DocumentStatus
from app.db.models.knowledge_base import KnowledgeBase


class KnowledgeBaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        name: str,
        description: str,
        routing_keywords: list[str],
        created_by: str,
    ) -> KnowledgeBase:
        kb = KnowledgeBase(
            name=name,
            description=description,
            routing_keywords=routing_keywords,
            status="ACTIVE",
            created_by=created_by,
        )
        self._session.add(kb)
        await self._session.flush()
        return kb

    async def get(self, knowledge_base_id: str) -> KnowledgeBase | None:
        return await self._session.get(KnowledgeBase, knowledge_base_id)

    async def list_by_ids(
        self, knowledge_base_ids: Sequence[str]
    ) -> list[KnowledgeBase]:
        """Fetch full knowledge-base entities by id (order preserved for diagnostics)."""
        if not knowledge_base_ids:
            return []
        stmt = select(KnowledgeBase).where(KnowledgeBase.id.in_(knowledge_base_ids))
        result = await self._session.execute(stmt)
        rows = list(result.scalars().all())
        order = {kb_id: i for i, kb_id in enumerate(knowledge_base_ids)}
        rows.sort(key=lambda kb: order.get(kb.id, len(order)))
        return rows

    async def list_answerable(self) -> list[KnowledgeBase]:
        """Full ACTIVE knowledge bases that have >=1 READY document (v1.2 routing)."""
        stmt = (
            select(KnowledgeBase)
            .where(
                KnowledgeBase.status == "ACTIVE",
                exists(
                    select(Document.id).where(
                        Document.knowledge_base_id == KnowledgeBase.id,
                        Document.status == DocumentStatus.READY.value,
                    )
                ),
            )
            .order_by(KnowledgeBase.created_at.asc(), KnowledgeBase.id.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def lock(self, knowledge_base_id: str) -> KnowledgeBase | None:
        stmt = (
            select(KnowledgeBase)
            .where(KnowledgeBase.id == knowledge_base_id)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> KnowledgeBase | None:
        stmt = select(KnowledgeBase).where(KnowledgeBase.name == name)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def count(self, status: str | None) -> int:
        stmt = select(func.count()).select_from(KnowledgeBase)
        if status is not None:
            stmt = stmt.where(KnowledgeBase.status == status)
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_page(
        self, status: str | None, limit: int, offset: int
    ) -> list[KnowledgeBase]:
        stmt = (
            select(KnowledgeBase)
            .order_by(KnowledgeBase.created_at.desc(), KnowledgeBase.id.desc())
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            stmt = stmt.where(KnowledgeBase.status == status)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def counts_for(self, kb_ids: list[str]) -> dict[str, tuple[int, int]]:
        """One GROUP BY query returning (total, ready) per knowledge base."""
        if not kb_ids:
            return {}
        stmt = (
            select(
                Document.knowledge_base_id,
                func.count().label("total"),
                func.sum(
                    func.if_(
                        Document.status == DocumentStatus.READY.value, 1, 0
                    )
                ).label("ready"),
            )
            .where(
                Document.knowledge_base_id.in_(kb_ids),
                Document.status != DocumentStatus.DELETED.value,
            )
            .group_by(Document.knowledge_base_id)
        )
        result = await self._session.execute(stmt)
        return {
            row.knowledge_base_id: (int(row.total), int(row.ready or 0))
            for row in result
        }

    async def count_documents(self, knowledge_base_id: str) -> tuple[int, int]:
        stmt = (
            select(
                func.count().label("total"),
                func.sum(
                    func.if_(
                        Document.status == DocumentStatus.READY.value, 1, 0
                    )
                ).label("ready"),
            )
            .where(
                Document.knowledge_base_id == knowledge_base_id,
                Document.status != DocumentStatus.DELETED.value,
            )
        )
        result = await self._session.execute(stmt)
        row = result.first()
        return (int(row.total), int(row.ready or 0))

    async def list_answerable_ids(self) -> list[str]:
        """ACTIVE knowledge bases with at least one READY document (v0.7)."""
        stmt = (
            select(KnowledgeBase.id)
            .where(
                KnowledgeBase.status == "ACTIVE",
                exists(
                    select(Document.id).where(
                        Document.knowledge_base_id == KnowledgeBase.id,
                        Document.status == DocumentStatus.READY.value,
                    )
                ),
            )
            .order_by(KnowledgeBase.created_at.asc(), KnowledgeBase.id.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
