"""Session request/response schemas (API output uses lowercase enums, RFC3339 UTC)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, field_validator

DEFAULT_SESSION_TITLE = "新对话"
MAX_TITLE_LENGTH = 200


class SessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None

    @field_validator("title")
    @classmethod
    def _normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("title 不能只包含空白字符")
        if len(stripped) > MAX_TITLE_LENGTH:
            raise ValueError("title 长度不能超过 200 个字符")
        return stripped


class SessionListItem(BaseModel):
    id: str
    title: str
    status: str
    message_count: int
    last_message_preview: str | None
    last_message_at: datetime | None
    created_at: datetime


class SessionDetail(BaseModel):
    id: str
    title: str
    status: str
    message_count: int
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class SessionListData(BaseModel):
    items: list[SessionListItem]


class SessionListEnvelope(BaseModel):
    data: SessionListData
    meta: PaginationMeta
    request_id: str


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC)


def build_session_list_item(
    *,
    id: str,
    title: str,
    status: str,
    message_count: int,
    last_message_preview: str | None,
    last_message_at: datetime | None,
    created_at: datetime,
) -> SessionListItem:
    return SessionListItem(
        id=id,
        title=title,
        status=status.lower(),
        message_count=message_count,
        last_message_preview=last_message_preview,
        last_message_at=_utc(last_message_at) if last_message_at is not None else None,
        created_at=_utc(created_at),
    )


def build_session_detail(
    *,
    id: str,
    title: str,
    status: str,
    message_count: int,
    last_message_at: datetime | None,
    created_at: datetime,
    updated_at: datetime,
) -> SessionDetail:
    return SessionDetail(
        id=id,
        title=title,
        status=status.lower(),
        message_count=message_count,
        last_message_at=_utc(last_message_at) if last_message_at is not None else None,
        created_at=_utc(created_at),
        updated_at=_utc(updated_at),
    )


def build_pagination_meta(page: int, page_size: int, total: int) -> PaginationMeta:
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return PaginationMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )
