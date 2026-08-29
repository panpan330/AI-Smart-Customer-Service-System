"""Message feedback request/response schemas."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.message_feedback import MessageFeedback

RatingValue = Literal["like", "dislike"]

_RATING_TO_DB = {"like": 1, "dislike": -1}
_DB_TO_RATING = {1: "like", -1: "dislike"}


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: RatingValue
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackOut(BaseModel):
    id: str
    message_id: str
    rating: str
    comment: str | None
    created_at: datetime
    updated_at: datetime


def rating_to_db(rating: str) -> int:
    return _RATING_TO_DB[rating]


def rating_from_db(rating: int) -> str:
    return _DB_TO_RATING[rating]


def build_feedback_out(feedback: MessageFeedback) -> FeedbackOut:
    return FeedbackOut(
        id=feedback.id,
        message_id=feedback.assistant_message_id,
        rating=rating_from_db(feedback.rating),
        comment=feedback.comment,
        created_at=feedback.created_at.replace(tzinfo=UTC),
        updated_at=feedback.updated_at.replace(tzinfo=UTC),
    )
