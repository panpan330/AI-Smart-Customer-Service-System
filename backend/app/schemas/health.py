"""Health check response models matching the frozen D0 contract."""

from typing import Literal

from pydantic import BaseModel


class LiveResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["backend"]
    version: str


class Dependencies(BaseModel):
    mysql: Literal["up", "down"]
    qdrant: Literal["up", "down"]
    llm_config: Literal["configured", "not_configured"]
    embedding_config: Literal["configured", "not_configured"]


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    dependencies: Dependencies
