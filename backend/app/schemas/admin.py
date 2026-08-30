"""Admin console schemas (v1.3): masked identifiers + metrics + paginated lists."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.common import SuccessEnvelope
from app.schemas.message import MessageOut
from app.schemas.session import PaginationMeta

# ---- masked user identifier ----

class MaskedUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    account: str | None  # masked email or phone


# ---- sessions list ----

class AdminSessionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    status: str
    user: MaskedUser
    message_count: int
    intent: str | None
    has_dislike: bool
    last_message_at: datetime | None
    created_at: datetime


class AdminSessionListData(BaseModel):
    items: list[AdminSessionItem]


class AdminSessionListEnvelope(SuccessEnvelope[AdminSessionListData]):
    meta: PaginationMeta


# ---- feedback list ----

class AdminFeedbackItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    user: MaskedUser
    session_id: str
    rating: str  # "like" | "dislike"
    comment: str | None
    question_summary: str | None
    answer_summary: str | None
    citation_count: int
    created_at: datetime


class AdminFeedbackListData(BaseModel):
    items: list[AdminFeedbackItem]


class AdminFeedbackListEnvelope(SuccessEnvelope[AdminFeedbackListData]):
    meta: PaginationMeta


# ---- metrics ----

class AdminMetricsOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted_questions: int
    completed_answers: int
    fallback_answers: int
    failed_answers: int
    fallback_rate: float
    positive_feedback: int
    negative_feedback: int
    average_first_token_latency_ms: int


class AdminMetricsOverviewEnvelope(SuccessEnvelope[AdminMetricsOverview]):
    pass


class AdminDailyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    accepted_questions: int
    completed_answers: int
    fallback_answers: int
    failed_answers: int


class AdminMetricsDailyData(BaseModel):
    timezone: str
    items: list[AdminDailyItem]


class AdminMetricsDailyEnvelope(SuccessEnvelope[AdminMetricsDailyData]):
    pass


class AdminSessionMessagesData(BaseModel):
    items: list[MessageOut]
