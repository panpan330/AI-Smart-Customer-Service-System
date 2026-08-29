"""Knowledge base admin endpoints: create, list, detail, patch."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.admin import get_current_admin
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.common import SuccessEnvelope
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseListData,
    KnowledgeBaseListEnvelope,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
)
from app.services.knowledge_base_service import KnowledgeBaseService

router = APIRouter(prefix="/api/v1/knowledge-bases", tags=["knowledge-bases"])


@router.post(
    "",
    response_model=SuccessEnvelope[KnowledgeBaseOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_base(
    body: KnowledgeBaseCreate,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[KnowledgeBaseOut]:
    service = KnowledgeBaseService(session)
    out = await service.create(
        created_by=admin.id,
        name=body.name,
        description=body.description,
        routing_keywords=body.routing_keywords or [],
    )
    return SuccessEnvelope(data=out, request_id=get_request_id(request))


@router.get("", response_model=KnowledgeBaseListEnvelope)
async def list_knowledge_bases(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    kb_status: Literal["active", "archived"] | None = Query(
        default=None, alias="status"
    ),
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseListEnvelope:
    service = KnowledgeBaseService(session)
    items, meta = await service.list_knowledge_bases(
        page, page_size, kb_status.upper() if kb_status else None
    )
    return KnowledgeBaseListEnvelope(
        data=KnowledgeBaseListData(items=items),
        meta=meta,
        request_id=get_request_id(request),
    )


@router.get("/{knowledge_base_id}", response_model=SuccessEnvelope[KnowledgeBaseOut])
async def get_knowledge_base(
    knowledge_base_id: UUID,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[KnowledgeBaseOut]:
    service = KnowledgeBaseService(session)
    out = await service.get(str(knowledge_base_id))
    return SuccessEnvelope(data=out, request_id=get_request_id(request))


@router.patch(
    "/{knowledge_base_id}", response_model=SuccessEnvelope[KnowledgeBaseOut]
)
async def update_knowledge_base(
    knowledge_base_id: UUID,
    body: KnowledgeBaseUpdate,
    request: Request,
    admin: User = Depends(get_current_admin),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[KnowledgeBaseOut]:
    service = KnowledgeBaseService(session)
    out = await service.update(
        str(knowledge_base_id),
        name=body.name,
        description=body.description,
        routing_keywords=body.routing_keywords,
        status=body.status,
    )
    return SuccessEnvelope(data=out, request_id=get_request_id(request))
