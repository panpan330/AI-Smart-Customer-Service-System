"""Automatic knowledge-base routing (v1.2) — pure-function evaluation + decision.

Given the candidate knowledge bases (ACTIVE with >=1 READY document), the raw
query and the per-KB Dense probe scores, this module produces a deterministic
routing decision: the most relevant KB alone (high confidence) or the two most
relevant (low confidence / cross-domain), never more than two. It never calls
the Embedding or Qwen API — the caller supplies the query vector (generated
once) and the Dense probe outcome, so routing itself is free of extra model
calls.

Routing signals (weighted, non-learned):
- ``routing_keywords`` exact substring hits (strong signal),
- lexical overlap of the query with ``name`` + ``description`` (2-grams),
- the highest Dense similarity from the probe.
"""

import re
from dataclasses import dataclass
from typing import Any

# Frozen weights and thresholds (deterministic, unit-tested).
_WEIGHT_KEYWORDS = 2.0
_WEIGHT_LEXICAL = 1.0
_WEIGHT_DENSE = 1.0
_CONFIDENT_DELTA = 0.8  # top1 - top2 score must exceed this for a single-KB route
_MAX_KBS = 2

# Strip punctuation/whitespace so 2-grams stay on meaningful CJK runs.
_SPLIT_RE = re.compile(r"[\s，。！？、；：（）()【】\[\]「」,.!?;:]+")


@dataclass(frozen=True)
class RouteDecision:
    knowledge_base_ids: tuple[str, ...]
    strategy: str  # "single" | "multi" | "none"
    confidence: float  # 0..1-ish margin between top choices


def _char_ngrams(text: str, n: int = 2) -> set[str]:
    """Character n-grams of the de-spaced text (CJK-friendly)."""
    cleaned = _SPLIT_RE.sub("", text or "")
    if len(cleaned) < n:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + n] for i in range(len(cleaned) - n + 1)}


def score_keywords(query: str, kb: Any) -> int:
    """Count how many configured routing keywords appear in the query."""
    query_l = (query or "").lower()
    hits = 0
    for kw in (kb.routing_keywords or []):
        kw = str(kw or "").lower()
        if kw and kw in query_l:
            hits += 1
    return hits


def score_lexical(query: str, kb: Any) -> float:
    """Fraction of the query's 2-grams covered by the KB name + description."""
    q_grams = _char_ngrams(query)
    if not q_grams:
        return 0.0
    kb_text = f"{kb.name or ''} {kb.description or ''}"
    kb_grams = _char_ngrams(kb_text)
    if not kb_grams:
        return 0.0
    overlap = len(q_grams & kb_grams)
    return overlap / len(q_grams)


def score_dense(dense_score: float | None) -> float:
    """Normalise a Dense similarity into a non-negative routing component."""
    if dense_score is None:
        return 0.0
    return max(0.0, float(dense_score))


def combined_score(
    query: str,
    kb: Any,
    *,
    dense_score: float | None,
) -> float:
    """Deterministic combined routing score for one knowledge base."""
    return (
        _WEIGHT_KEYWORDS * score_keywords(query, kb)
        + _WEIGHT_LEXICAL * score_lexical(query, kb)
        + _WEIGHT_DENSE * score_dense(dense_score)
    )


def decide(
    query: str,
    kbs: list[Any],
    dense_scores: dict[str, float],
) -> RouteDecision:
    """Pick the 1-2 most relevant knowledge bases, deterministically.

    Priorities (highest first):
    1. A knowledge base whose ``routing_keywords`` is hit is a strong signal.
       - exactly ONE KB hits -> that KB alone (keyword-exclusive, wins over any
         Dense/lexical score gap).
       - >=2 distinct KBs each hit their own keyword -> the top two (cross-domain).
    2. No keyword hit -> fall back to the combined (lexical + Dense) score and
       the confidence margin, picking 1 (clear win) or 2 (low confidence).
    Never more than two KBs; if nothing scores positive -> ``none``.
    """
    if not kbs:
        return RouteDecision(knowledge_base_ids=(), strategy="none", confidence=0.0)

    kw_hit = [kb for kb in kbs if score_keywords(query, kb) > 0]
    if kw_hit:
        kw_scored = sorted(
            (
                (
                    combined_score(query, kb, dense_score=dense_scores.get(kb.id)),
                    kb.id,
                    kb,
                )
                for kb in kw_hit
            ),
            key=lambda t: (-t[0], t[1]),
        )
        if len(kw_scored) == 1:
            return RouteDecision(
                knowledge_base_ids=(kw_scored[0][1],),
                strategy="single",
                confidence=1.0,
            )
        ids = tuple(item[1] for item in kw_scored[:2])
        margin = round(kw_scored[0][0] - kw_scored[1][0], 4)
        return RouteDecision(
            knowledge_base_ids=ids,
            strategy="multi",
            confidence=margin,
        )

    # No keyword signal: use lexical + Dense combined score and confidence gap.
    scored = sorted(
        (
            (
                combined_score(query, kb, dense_score=dense_scores.get(kb.id)),
                kb.id,
                kb,
            )
            for kb in kbs
        ),
        key=lambda t: (-t[0], t[1]),
    )
    top = scored[0]
    if top[0] <= 0.0:
        return RouteDecision(knowledge_base_ids=(), strategy="none", confidence=0.0)

    second = scored[1] if len(scored) > 1 else None
    margin = top[0] - (second[0] if second else 0.0)
    if second is not None and margin < _CONFIDENT_DELTA:
        ids = (scored[0][1], scored[1][1])
        return RouteDecision(
            knowledge_base_ids=ids,
            strategy="multi",
            confidence=round(margin, 4),
        )

    return RouteDecision(
        knowledge_base_ids=(top[1],),
        strategy="single",
        confidence=round(margin, 4),
    )
