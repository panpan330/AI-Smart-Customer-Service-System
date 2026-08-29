"""Answer stream request schema (v0.7 §4.1)."""

from pydantic import BaseModel, Field


class AnswerStreamRequest(BaseModel):
    question: str = Field(min_length=1)
