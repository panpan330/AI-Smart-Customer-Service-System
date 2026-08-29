"""Feedback endpoints: create/update (PUT) and cancel (DELETE)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import get_current_user
from app.core.request_id import get_request_id
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.common import SuccessEnvelope
from app.schemas.feedback import FeedbackOut, FeedbackRequest, build_feedback_out
from app.services.feedback_service import FeedbackService

router = APIRouter(prefix="/api/v1/messages", tags=["feedback"])


@router.put("/{message_id}/feedback", response_model=SuccessEnvelope[FeedbackOut])
async def upsert_feedback(
    message_id: UUID,
    body: FeedbackRequest,
    response: Response,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> SuccessEnvelope[FeedbackOut]:
    service = FeedbackService(session)
    feedback, created = await service.upsert_feedback(
        user.id, str(message_id), body.rating, body.comment
    )
    response.status_code = (
        status.HTTP_201_CREATED if created else status.HTTP_200_OK
    )
    return SuccessEnvelope(
        data=build_feedback_out(feedback), request_id=get_request_id(request)
    )


@router.delete("/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def delete_feedback(
    message_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    service = FeedbackService(session)
    await service.delete_feedback(user.id, str(message_id))
    # 204 不得包含 JSON body，但必须带合法的 X-Request-ID
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"X-Request-ID": get_request_id(request)},
    )
