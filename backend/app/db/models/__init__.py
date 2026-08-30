"""ORM models for all business tables. Importing this module registers
every table on Base.metadata (used by tests and schema introspection)."""

from app.db.models.answer_run import (
    AnswerRun,
    AnswerRunStatus,
)
from app.db.models.chat_session import (
    ChatSession,
    ChatSessionStatus,
)
from app.db.models.daily_usage_counter import DailyUsageCounter
from app.db.models.document import (
    Document,
    DocumentFailureStage,
    DocumentStatus,
)
from app.db.models.document_chunk import DocumentChunk
from app.db.models.document_job import (
    DocumentJob,
    DocumentJobOperation,
    DocumentJobStatus,
)
from app.db.models.index_version import (
    IndexVersion,
    IndexVersionStatus,
)
from app.db.models.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseStatus,
)
from app.db.models.message import (
    FinishReason,
    Message,
    MessageRole,
    MessageStatus,
)
from app.db.models.message_citation import MessageCitation
from app.db.models.message_feedback import (
    FeedbackRating,
    MessageFeedback,
)
from app.db.models.message_suggestion import MessageSuggestion
from app.db.models.retrieval_result import (
    RetrievalDecision,
    RetrievalResultRow,
)
from app.db.models.user import User, UserRole, UserStatus, utc_now

__all__ = [
    "AnswerRun",
    "AnswerRunStatus",
    "ChatSession",
    "ChatSessionStatus",
    "Document",
    "DocumentChunk",
    "DailyUsageCounter",
    "DocumentFailureStage",
    "DocumentJob",
    "DocumentJobOperation",
    "DocumentJobStatus",
    "DocumentStatus",
    "FeedbackRating",
    "FinishReason",
    "IndexVersion",
    "IndexVersionStatus",
    "KnowledgeBase",
    "KnowledgeBaseStatus",
    "Message",
    "MessageCitation",
    "MessageFeedback",
    "MessageRole",
    "MessageSuggestion",
    "MessageStatus",
    "RetrievalDecision",
    "RetrievalResultRow",
    "User",
    "UserRole",
    "UserStatus",
    "utc_now",
]
