"""Shared envelope models (D0 success/error envelopes)."""

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    retryable: bool = False


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
    request_id: str


class SuccessEnvelope[T](BaseModel):
    data: T
    request_id: str
