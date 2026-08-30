"""Intent detection + query rewrite, one aux-model call (v1.1 §intent).

A single non-streaming call to the auxiliary model classifies the user
question into one of the frozen intents and, when needed, rewrites a
follow-up into a standalone retrieval query. The two tasks share one call so
each new question costs at most one extra aux call before retrieval.

Contract: the model returns a JSON object
``{"intent": "...", "rewritten_question": "..."}`` where ``intent`` is one of
``product_consultation | after_sales | chitchat | complaint | unknown`` and
``rewritten_question`` is the standalone query (the original question when no
rewrite is needed). On any failure or invalid JSON the classification safely
falls back to ``unknown`` and the original question — intent detection never
blocks the question/answer flow.
"""

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.ai.rag.history import HistoryTurn

# Frozen intent vocabulary exposed to the frontend and persisted as
# messages.intent_code (USER messages).
VALID_INTENTS = frozenset(
    {
        "product_consultation",
        "after_sales",
        "chitchat",
        "complaint",
        "unknown",
    }
)

_JSON_EXTRACT = re.compile(r"\{.*\}", re.DOTALL)

# A follow-up rewrite is only worthwhile when the question is short or uses an
# anaphora; intent detection, however, always runs (it is a classification).
_SHORT_QUESTION_CHARS = 8
_PRONOUNS = ("它", "其", "这", "那", "该", "此", "上述", "这样", "那些", "呢", "嘛")

ProviderComplete = Callable[..., Awaitable[object]]


@dataclass(frozen=True)
class IntentResult:
    intent: str
    rewritten_question: str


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


def needs_rewrite(question: str) -> bool:
    """Rule-based gate: does this question likely need a standalone rewrite?"""
    if not question:
        return False
    text = question.strip()
    if len(text) <= _SHORT_QUESTION_CHARS:
        return True
    return any(p in text for p in _PRONOUNS)


async def classify_and_rewrite(
    question: str,
    history: list[HistoryTurn],
    provider: ProviderComplete,
    max_output_tokens: int = 220,
    temperature: float = 0.0,
) -> IntentResult:
    """Return intent + (maybe rewritten) standalone question, never raising.

    Falls back to ``intent="unknown"`` and the original question on any
    provider error or invalid JSON so the answer flow is never blocked.
    """
    hist_text = "\n".join(
        f"{'用户' if t.role == 'user' else '客服'}：{t.content}" for t in history[-6:]
    )
    messages = [
        {
            "role": "system",
            "content": (
                '你只输出一个 JSON：{"intent": "...", "rewritten_question": "..."}。'
                "intent 取值只能是 product_consultation | after_sales | chitchat | complaint "
                "| unknown。各意图判定边界如下："
                "product_consultation=购买前对产品功能、规格、价格、库存、型号差异等的咨询；"
                "after_sales=退货、退款、换货、保修、维修、售后处理、物流订单与购买后服务问题；"
                "complaint=明确表达不满、投诉、维权、要求升级或投诉处理；"
                "chitchat=闲聊、问候、寒暄或与客服业务无关的问题；"
                "unknown=确实无法判断或无法归类。"
                "rewritten_question 是改写后能独立检索的问题；"
                "若问题本身可以独立检索（无需改写），rewritten_question 放原问题原样。"
                "如果无法判断意图，intent 放 unknown。"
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
            run_id="intent",
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
    except Exception:  # noqa: BLE001 意图/改写失败不阻断问答，回退 unknown + 原问题
        return IntentResult(intent="unknown", rewritten_question=question)

    content = getattr(result, "content", None) or ""
    payload = _extract_json(content)
    intent = str(payload.get("intent", "")).strip().lower()
    if intent not in VALID_INTENTS:
        intent = "unknown"
    rewritten = str(payload.get("rewritten_question", "")).strip()
    if not rewritten:
        rewritten = question
    return IntentResult(intent=intent, rewritten_question=rewritten)
