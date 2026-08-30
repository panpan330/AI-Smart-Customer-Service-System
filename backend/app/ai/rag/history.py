"""Shared history-turn value object used across RAG prompt and conversation repo."""
from dataclasses import dataclass


@dataclass(frozen=True)
class HistoryTurn:
    role: str  # "user" | "assistant"
    content: str
