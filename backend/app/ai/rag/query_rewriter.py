"""Query rewrite (v0.8 §6, hybrid): rule-based trigger + aux-model standalone query.

Only questions that look like a follow-up (pronoun/anaphora or a short bare
question) are rewritten. The rewrite calls `QwenChatProvider.complete` with the
AUX model (single non-streaming call, never retried); on any failure it returns
`None` so the caller safely falls back to the original question.
"""

import json
import re
from collections.abc import Awaitable, Callable

from app.ai.rag.history import HistoryTurn

_PRONOUNS = (
    "它", "其", "这", "那", "该", "此", "上述", "这样", "那些", "其",
    "呢", "嘛",
)

_JSON_EXTRACT = re.compile(r"\{.*\}", re.DOTALL)

# A follow-up rewrite is only worthwhile when the question is short or uses
# an anaphora; a lone pronoun-less short question may still resolve to a
# standalone query, so we only judge by length + pronoun presence.
_SHORT_QUESTION_CHARS = 8


def needs_rewrite(question: str) -> bool:
    """Rule-based gate: does this question likely need a standalone rewrite?"""
    if not question:
        return False
    text = question.strip()
    if len(text) <= _SHORT_QUESTION_CHARS:
        return True
    return any(p in text for p in _PRONOUNS)


ProviderComplete = Callable[..., Awaitable[object]]


def _extract_json(content: str) -> dict[str, object]:
    """Pull the first JSON object out of a possibly verbose model reply."""
    match = _JSON_EXTRACT.search(content or "")
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
    except (ValueError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def rewrite(
    question: str,
    history: list[HistoryTurn],
    provider: ProviderComplete,
    max_output_tokens: int = 160,
    temperature: float = 0.0,
) -> str | None:
    """Rewrite the follow-up into a standalone query, or None on any failure."""
    hist_text = "\n".join(
        f"{'用户' if t.role == 'user' else '客服'}：{t.content}" for t in history[-6:]
    )
    messages = [
        {
            "role": "system",
            "content": (
                "你只输出一个问题改写结果 JSON：{\"query\": \"<改写后的独立问题>\"}。"
                "改写要保留用户指向的实体，让问题可以独立检索。若无需改写，query 放原样。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"<current_question>\n{question.strip()}\n</current_question>\n"
                f"<conversation_history>\n{hist_text}\n</conversation_history>"
            ),
        },
    ]
    try:
        result = await provider(
            messages,
            run_id="rewrite",
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
    except Exception:  # noqa: BLE001 改写失败不重试，直接回退原问题
        return None
    content = getattr(result, "content", None) or ""
    payload = _extract_json(content)
    query = str(payload.get("query", "")).strip()
    return query or None
