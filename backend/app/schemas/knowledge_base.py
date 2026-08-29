"""Knowledge base request/response schemas."""

from datetime import UTC, datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

MAX_KEYWORDS = 50
MAX_KEYWORD_LENGTH = 80


def _trim_length(value: str, max_len: int, field: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field} 不能只包含空白字符")
    if len(stripped) > max_len:
        raise ValueError(f"{field} 长度不能超过 {max_len} 个字符")
    return stripped


class KnowledgeBaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    routing_keywords: list[str] | None = None

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str) -> str:
        return _trim_length(value, 150, "name")

    @field_validator("description")
    @classmethod
    def _normalize_description(cls, value: str) -> str:
        return _trim_length(value, 5000, "description")

    @field_validator("routing_keywords")
    @classmethod
    def _normalize_keywords(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if len(value) > MAX_KEYWORDS:
            raise ValueError(f"routing_keywords 最多 {MAX_KEYWORDS} 项")
        seen: set[str] = set()
        result: list[str] = []
        for item in value:
            keyword = item.strip()
            if not keyword:
                raise ValueError("routing_keywords 项不能只包含空白字符")
            if len(keyword) > MAX_KEYWORD_LENGTH:
                raise ValueError(f"routing_keywords 项长度不能超过 {MAX_KEYWORD_LENGTH}")
            folded = keyword.casefold()
            if folded not in seen:
                seen.add(folded)
                result.append(keyword)
        return result


class KnowledgeBaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = None
    routing_keywords: list[str] | None = None
    status: Literal["active", "archived"] | None = None

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _trim_length(value, 150, "name")

    @field_validator("description")
    @classmethod
    def _normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _trim_length(value, 5000, "description")

    @field_validator("routing_keywords")
    @classmethod
    def _normalize_keywords(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if len(value) > MAX_KEYWORDS:
            raise ValueError(f"routing_keywords 最多 {MAX_KEYWORDS} 项")
        seen: set[str] = set()
        result: list[str] = []
        for item in value:
            keyword = item.strip()
            if not keyword:
                raise ValueError("routing_keywords 项不能只包含空白字符")
            if len(keyword) > MAX_KEYWORD_LENGTH:
                raise ValueError(f"routing_keywords 项长度不能超过 {MAX_KEYWORD_LENGTH}")
            folded = keyword.casefold()
            if folded not in seen:
                seen.add(folded)
                result.append(keyword)
        return result

    @model_validator(mode="after")
    def _at_least_one_no_null(self) -> Self:
        provided = self.model_fields_set
        if not provided:
            raise ValueError("至少需要提供一个字段")
        for field in provided:
            if getattr(self, field) is None:
                raise ValueError(f"{field} 不允许为 null")
        return self


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str
    routing_keywords: list[str]
    status: str
    document_count: int
    ready_document_count: int
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseListData(BaseModel):
    items: list[KnowledgeBaseOut]


class KnowledgeBaseListEnvelope(BaseModel):
    data: KnowledgeBaseListData
    meta: dict[str, Any]
    request_id: str


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC)


def build_knowledge_base_out(
    *,
    id: str,
    name: str,
    description: str,
    routing_keywords: list[str],
    status: str,
    document_count: int,
    ready_document_count: int,
    created_at: datetime,
    updated_at: datetime,
) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=id,
        name=name,
        description=description,
        routing_keywords=routing_keywords,
        status=status.lower(),
        document_count=document_count,
        ready_document_count=ready_document_count,
        created_at=_utc(created_at),
        updated_at=_utc(updated_at),
    )
