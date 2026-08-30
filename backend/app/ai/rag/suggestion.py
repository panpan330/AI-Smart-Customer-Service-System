"""Follow-up suggestion generation (v1.1, one aux-model call per answer).

After a normal, evidence-backed answer completes, a single non-streaming call
to the auxiliary model produces 2-3 clickable follow-up questions. This is a
best-effort enhancement: on any failure or invalid JSON it returns an empty
list and the primary answer's completion status is never changed.
"""

import json
import re
from collections.abc import Awaitable, Callable

from app.ai.rag.history import HistoryTurn

_JSON_EXTRACT = re.compile(r"\{.*\}", re.DOTALL)

ProviderComplete = Callable[..., Awaitable[object]]

_MAX_SUGGESTIONS = 3
_MIN_SUGGESTIONS = 2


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


async def generate_suggestions(
    question: str,
    answer: str,
    history: list[HistoryTurn],
    provider: ProviderComplete,
    max_output_tokens: int = 200,
    temperature: float = 0.0,
) -> list[str]:
    """Return 2-3 follow-up questions, or an empty list on any failure.

    Never raises: a suggestion failure must not alter the primary answer's
    successful status.
    """
    hist_text = "\n".join(
        f"{'用户' if t.role == 'user' else '客服'}：{t.content}" for t in history[-4:]
    )
    messages = [
        {
            "role": "system",
            "content": (
                '你只输出一个 JSON：{"suggestions": ["...", "..."]}。'
                "根据当前问答，给出 2 到 3 个用户可能继续追问的独立问题。"
                "每条不超过 100 字，紧扣刚才回答涉及的实体与知识库内容，"
                "不要编造知识库没有的信息。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"<question>\n{question.strip()}\n</question>\n"
                f"<answer>\n{answer}\n</answer>\n"
                f"<conversation_history>\n{hist_text}\n</conversation_history>"
            ),
        },
    ]
    try:
        result = await provider(
            messages,
            run_id="suggestions",
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
    except Exception:  # noqa: BLE001 建议失败不改变回答成功状态
        return []

    content = getattr(result, "content", None) or ""
    payload = _extract_json(content)
    raw = payload.get("suggestions")
    if not isinstance(raw, list):
        return []
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if not text or len(text) > 500:
            continue
        if text not in cleaned:
            cleaned.append(text)
        if len(cleaned) == _MAX_SUGGESTIONS:
            break
    if len(cleaned) < _MIN_SUGGESTIONS:
        return []
    return cleaned
