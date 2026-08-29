"""Message response schemas for cursor-based history reads."""

from datetime import UTC, datetime

from pydantic import BaseModel

from app.schemas.feedback import FeedbackOut


class MessageOut(BaseModel):
    id: str
    sequence_no: int
    role: str
    content: str
    status: str
    intent: str | None
    finish_reason: str | None = None
    citations: list[str] = []
    suggestions: list[str] = []
    feedback: FeedbackOut | None = None
    created_at: datetime


class MessagePageData(BaseModel):
    items: list[MessageOut]
    has_more: bool
    next_after_sequence_no: int


def build_message_out(
    *,
    id: str,
    sequence_no: int,
    role: str,
    content: str,
    status: str,
    intent_code: str | None,
    finish_reason: str | None,
    created_at: datetime,
    feedback: FeedbackOut | None = None,
) -> MessageOut:
    return MessageOut(
        id=id,
        sequence_no=sequence_no,
        role=role.lower(),
        content=content,
        status=status.lower(),
        intent=intent_code,
        finish_reason=finish_reason.lower() if finish_reason is not None else None,
        citations=[],
        suggestions=[],
        feedback=feedback,
        created_at=created_at.replace(tzinfo=UTC),
    )
