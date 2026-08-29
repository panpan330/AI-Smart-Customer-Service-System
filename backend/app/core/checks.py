"""Presence and placeholder checks for AI provider configuration.

Only explicit placeholder forms are treated as invalid; a value that merely
contains "xxx" must never be rejected. No paid API is ever called here.
"""

from app.core.config import Settings

_PLACEHOLDER_MARKERS = (
    "replace_",
    "your_",
    "change_me",
    "changeme",
    "example",
    "placeholder",
)


def is_missing_or_placeholder(value: str) -> bool:
    text = (value or "").strip()
    if not text:
        return True
    lowered = text.lower()
    if "<" in lowered and ">" in lowered:
        return True
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


async def check_llm_config(settings: Settings) -> None:
    required = (
        settings.qwen_api_key.get_secret_value(),
        settings.qwen_base_url,
        settings.qwen_primary_model,
        settings.qwen_aux_model,
    )
    if any(is_missing_or_placeholder(value) for value in required):
        raise ValueError("LLM configuration is missing or still a placeholder")


async def check_embedding_config(settings: Settings) -> None:
    required = (
        settings.embedding_api_key.get_secret_value(),
        settings.embedding_base_url,
        settings.embedding_model,
    )
    if any(is_missing_or_placeholder(value) for value in required):
        raise ValueError("Embedding configuration is missing or still a placeholder")
    if settings.embedding_dimensions != 1024:
        raise ValueError("Embedding dimensions are not configured for v0.5")
