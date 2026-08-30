"""Evidence Guard Pipeline (v1.4): cards, P0-P4 priority, budget, conflicts, plan.

Pure, deterministic layer over the existing ``EvidenceSelection`` — no DB, no
model calls, so the whole Guard can be evaluated by an offline harness. It:

1. turns each selected candidate into a traceable ``EvidenceCard`` (with the
   source/document/heading identity and a P0-P4 priority);
2. groups by document + heading / normalized topic, dedups high-overlap
   neighbours, and checks multi-sub-question anchor coverage;
3. assigns a priority (P4=P1/P2/P3 from signals, P4 = conversation history);
4. applies a dynamic character budget in fixed order P4 -> P3 -> repeated P2
   (never deleting P1; if P1 cannot fit it raises ``P1OverBudget`` -> fallback);
5. detects cross-document rule conflicts into a ``ConflictSet`` that must be
   presented together with their applicable conditions (no arbitrary pick);
6. emits an ``AnswerPlan`` of only the must-cover points + Source IDs (no chain).

The frozen system-rule priority class P0 (safety / answer rules) is handled by
the caller: it records ``guard_triggered`` and is not drawn from candidates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ai.rag.evidence import SelectedEvidence, normalize_text

# ---- priorities ----

P0 = "P0"  # system safety / answer rules (caller-supplied, not from candidates)
P1 = "P1"  # key rules: prohibition/must/condition/exception/amount/time/limit
P2 = "P2"  # facts that directly answer the question
P3 = "P3"  # background / supplementary (trim first among candidates)
P4 = "P4"  # conversation history (trimmed absolutely first)

_PRIORITY_ORDER = (P1, P2, P3)  # ascending presentation order for candidates
_TRIM_ORDER = (P4, P3, P2)  # trimming order: P4 -> P3 -> repeated P2


class P1OverBudget(Exception):
    """The P1 key rules cannot fit the budget; caller must fall back."""


# ---- P1/P2/P3 signal classification (deterministic regex) ----

# prohibition / obligation / condition / exception / amount / time / limit
_SIGNAL_PROHIBIT = re.compile(
    r"不得|禁止|严禁|不能|不可|不允许|不应|切勿|请勿|不准"
)
_SIGNAL_OBLIGATE = re.compile(
    r"必须|必修|需(?:要)?|应当|应该|须|务必|应[当该]|要求|需要提供"
)
_SIGNAL_CONDITION = re.compile(
    r"如果|若|仅限|仅适用|仅.*适用|当.*时|在.*情况下|除非|除.*外|例外|前提|只有|条件"
)
_SIGNAL_LIMIT = re.compile(
    r"上限|上限为|最多|至多|不超过|不低于|至少|最少|门槛|阈值|封顶|超出|以上|以下|内[的]"
)
_SIGNAL_AMOUNT = re.compile(
    r"[¥￥]|(?:金额|价格|费用|赔付|补偿)\s*\d|"
    r"\d+(?:\.\d+)?\s*(?:万|千)?\s*(?:元|折|次|件|个|倍|‰|%|元人民币)"
)
_SIGNAL_TIME = re.compile(
    r"\d+(?:\.\d+)?\s*(?:天|日|个月|月|年|小时|分钟|周|工作日|自然日)"
    r"(?:\s*(?:之?内|以?内|以上|以内|后|前|起|截止|为限))|"
    r"[一二三四五六七八九十百]+(?:天|日|个?月|年|周|工作日)"
    r"(?:\s*(?:之?内|以?内|以上|以内|后|前|起|截止|为限))"
)


def _key_rule_signal(text: str) -> tuple[str, str]:
    """Return (P1, matched_signal) if a key-rule signal is present.

    Order matters: prohibitions/obligations/conditions/limits first, then
    amounts and (tightened) time windows — a bare year is NOT a duration rule.
    """
    for regex, name in (
        (_SIGNAL_PROHIBIT, "prohibit"),
        (_SIGNAL_OBLIGATE, "obligate"),
        (_SIGNAL_CONDITION, "condition"),
        (_SIGNAL_LIMIT, "limit"),
        (_SIGNAL_AMOUNT, "amount"),
        (_SIGNAL_TIME, "time"),
    ):
        if regex.search(text):
            return (P1, name)
    return ("", "")


def _query_relevant(content: str, query: str) -> bool:
    """A candidate directly answers the question when every strong query anchor
    appears in the content, or (no strong anchors) the lexical anchor coverage
    is high."""
    from app.ai.rag.evidence import (
        extract_lexical_anchors,
        extract_strong_anchors,
        lexical_anchor_coverage,
    )

    anchors = extract_strong_anchors(query)
    if anchors:
        return strong_in(content, anchors)
    # no numeric/unit anchor: rely on lexical overlap
    coverage = lexical_anchor_coverage(
        extract_lexical_anchors(query), content
    )
    return coverage >= 0.5


def classify(content: str, query: str) -> tuple[str, str | None]:
    """Assign P1 (key rule) / P2 (direct fact) / P3 (background)."""
    prio, signal = _key_rule_signal(content)
    if prio == P1:
        return (P1, signal)
    if _query_relevant(content, query):
        return (P2, None)
    return (P3, None)


# ---- evidence card ----

@dataclass(frozen=True)
class EvidenceCard:
    source_no: int
    chunk_id: str
    document_id: str
    document_name: str
    heading: str | None
    content: str
    content_hash: str
    priority: str  # P1 / P2 / P3
    signal: str | None = None  # matched key-rule signal name


def _topic_key(card: EvidenceCard) -> tuple[str, str]:
    """Group key: document + normalized heading/topic."""
    heading = (card.heading or "").strip().lower()
    return (card.document_id, heading)


# ---- neighbour high-overlap dedup ----

def _tokenize(text: str) -> set[str]:
    # Simple CJK + alnum tokens for overlap; re-use normalize+bigrams is fine.
    compact = re.sub(r"\s+", "", text)
    tokens: set[str] = set(re.findall(r"[A-Za-z0-9]+", compact))
    for run in re.findall(r"[\u4e00-\u9fff]+", compact):
        if len(run) >= 2:
            for i in range(len(run) - 1):
                tokens.add(run[i : i + 2])
    return tokens


def _overlap(a: str, b: str) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


# ---- multi-sub-question coverage ----

def _split_subquestions(query: str) -> list[str]:
    """Split a question on coordinating separators into sub-clauses."""
    parts = re.split(r"[，,；;。！？!?]|\s+(?:和|与|以及|或|及|并)\s+", query.strip())
    return [p.strip() for p in parts if p.strip()]


def subquestion_coverage(query: str, cards: list[EvidenceCard]) -> dict[str, bool]:
    """For each sub-clause, whether any card preserves its strong anchors."""
    from app.ai.rag.evidence import extract_strong_anchors

    result: dict[str, bool] = {}
    for sub in _split_subquestions(query):
        anchors = extract_strong_anchors(sub)
        covered = False
        if not anchors:
            covered = True
        else:
            for card in cards:
                if strong_in(card.content, anchors):
                    covered = True
                    break
        result[sub] = covered
    return result


def strong_in(content: str, anchors: set[str]) -> bool:
    compact = normalize_text(content).replace(" ", "")
    return all(a in compact for a in anchors)


# ---- conflict detection ----

@dataclass(frozen=True)
class ConflictSet:
    """A set of rules that conflict on the same dimension and must be shown
    together with their applicable conditions (never arbitrarily selected)."""

    dimension: str  # e.g. "amount" | "time" | "limit" | "negation"
    cards: tuple[EvidenceCard, ...]
    applicable: tuple[str, ...]  # extracted applicable conditions per card


def _cn_to_int(text: str) -> str | None:
    """Convert a leading Chinese-numeral duration to 'N' (simple 1..99)."""
    mapping = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
               "六": 6, "七": 7, "八": 8, "九": 9}
    value = 0
    seen = False
    for ch in text:
        if ch in mapping:
            value = value * 10 + mapping[ch]
            seen = True
        elif ch == "十":
            value = (value or 1) * 10
            seen = True
        else:
            break
    return str(value) if seen else None


def _extract_value(text: str, dimension: str) -> str | None:
    if dimension == "amount":
        m = re.search(r"\d+(?:\.\d+)?\s*(?:元|天|日|月|年|折|次|件|个|倍|%|‰)", text)
    elif dimension == "time":
        m = re.search(
            r"(\d+(?:\.\d+)?|[一二两三四五六七八九十]+)\s*"
            r"(天|日|个?月|年|周|工作日|自然日|小时|分钟)",
            text,
        )
    elif dimension == "limit":
        m = re.search(r"\d+(?:\.\d+)?\s*[%]?|上限|最多|至少", text)
    else:
        m = None
    if m is None:
        return None
    value = m.group(1) if dimension == "time" else m.group(0)
    if dimension == "time" and any(ch.isdigit() is False and ch not in " " for ch in value):
        cn = _cn_to_int(value)
        if cn is not None:
            value = cn + "天"
    return value


def _condition_of(text: str) -> str:
    """Extract the applicable/condition phrase (what the rule applies to)."""
    m = re.search(
        r"(?:仅(?:限|适用).{0,12}|当.{0,12}(?:时|情况下)|除.{0,12}外|"
        r"在.{0,12}(?:情况下|内|时)|只有.{0,12}才).{0,20}",
        text,
    )
    return m.group(0) if m else ""


def detect_conflicts(cards: list[EvidenceCard]) -> tuple[ConflictSet, ...]:
    """Group cards whose extracted rule values conflict on a dimension.

    Works across documents (a cross-document rule conflict) — the conflicting
    cards become a ``ConflictSet`` that must be presented together with their
    applicable conditions; the model must not arbitrarily pick one.
    """
    conflicts: list[ConflictSet] = []
    for dimension in ("amount", "time", "limit"):
        by_value: dict[str, list[EvidenceCard]] = {}
        for card in cards:
            val = _extract_value(card.content, dimension)
            if val is None:
                continue
            by_value.setdefault(val, []).append(card)
        if len(by_value) <= 1:
            continue
        conflicting = sorted(
            (c for lst in by_value.values() for c in lst),
            key=lambda c: c.source_no,
        )
        conflicts.append(
            ConflictSet(
                dimension=dimension,
                cards=tuple(conflicting),
                applicable=tuple(_condition_of(c.content) for c in conflicting),
            )
        )
    return tuple(conflicts)


# ---- budget ----

@dataclass(frozen=True)
class BudgetResult:
    kept: tuple[EvidenceCard, ...]  # in presentation (priority) order
    trimmed: tuple[EvidenceCard, ...]
    fit: bool  # P1 fully retained


def apply_budget(cards: list[EvidenceCard], budget_chars: int) -> BudgetResult:
    """Trim in fixed order P4 -> P3 -> repeated P2; never delete P1.

    ``budget_chars`` approximates a token budget (characters). The P1 key rules
    are always kept; if they alone exceed the budget, ``fit`` is False and the
    caller must fall back (P1OverBudget semantics).
    """
    p1 = [c for c in cards if c.priority == P1]
    p2 = [c for c in cards if c.priority == P2]
    p3 = [c for c in cards if c.priority == P3]
    p1_cost = _cost(p1)
    if p1_cost > budget_chars:
        return BudgetResult(kept=(), trimmed=tuple(cards), fit=False)

    remaining = budget_chars - p1_cost
    p2_kept, leftover, p2_trimmed = _fill(p2, remaining)
    p3_kept, _, p3_trimmed = _fill(p3, leftover)
    kept = _order(p1, p2_kept, p3_kept)
    trimmed = tuple(p2_trimmed + p3_trimmed)
    return BudgetResult(kept=tuple(kept), trimmed=trimmed, fit=True)


def _cost(cards: list[EvidenceCard]) -> int:
    return sum(len(c.content) for c in cards)


def _fill(
    cards: list[EvidenceCard], budget: int
) -> tuple[list[EvidenceCard], int, list[EvidenceCard]]:
    """Greedily keep cards (in given order) until budget is exhausted."""
    kept: list[EvidenceCard] = []
    trimmed: list[EvidenceCard] = []
    used = 0
    for card in cards:
        if used + len(card.content) <= budget:
            kept.append(card)
            used += len(card.content)
        else:
            trimmed.append(card)
    return kept, budget - used, trimmed


def _order(p1: list[EvidenceCard], p2: list[EvidenceCard],
           p3: list[EvidenceCard]) -> list[EvidenceCard]:
    for group in (p2, p3):
        group.sort(key=lambda c: c.source_no)
    p1.sort(key=lambda c: c.source_no)
    return p1 + p2 + p3


# ---- plan + observability ----

@dataclass(frozen=True)
class AnswerPoint:
    label: str
    source_ids: tuple[int, ...]


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reasons: tuple[str, ...]
    corrections: int  # number of directed corrections applied (0..max)
    coverage_gaps: tuple[int, ...] = ()  # must-cover P1/conflict sources missed


def verify_answer(
    content: str,
    guard: GuardPlan,
    used_source_ids: frozenset[int],
) -> VerificationResult:
    """Deterministic high-risk verification (no model call in v1.4).

    ``ok`` is True only when every cited S# is among the allowed (retained /
    visible) sources — the safety property "never present an unsupported or
    unauthorized citation". Sources that were trimmed by the budget are also
    not allowed. Missing coverage (a must-cover P1/conflict source the answer
    did not cite) is reported in ``coverage_gaps`` so the caller can make one
    directed correction; it does NOT make ``ok`` False on its own.
    """
    import re as _re

    allowed = frozenset(c.source_no for c in guard.cards)
    cited = {int(m) for m in _re.findall(r"\[S(\d+)\]", content)}
    reasons: list[str] = []
    bad_cites = cited - allowed
    if bad_cites:
        reasons.append(f"CITED_WITHOUT_EVIDENCE:{sorted(bad_cites)}")
    plan_ids = guard.answer_plan.source_ids()
    gaps = tuple(sorted(plan_ids - cited))
    ok = not reasons
    return VerificationResult(
        ok=ok,
        reasons=tuple(reasons),
        corrections=0,
        coverage_gaps=gaps,
    )


@dataclass(frozen=True)
class AnswerPlan:
    """Must-cover points + Source IDs only; no rationale / chain."""

    points: tuple[AnswerPoint, ...]

    def source_ids(self) -> frozenset[int]:
        ids: set[int] = set()
        for p in self.points:
            ids.update(p.source_ids)
        return frozenset(ids)


@dataclass(frozen=True)
class GuardPlan:
    """The v1.4 Evidence Guard output."""

    cards: tuple[EvidenceCard, ...]  # final presentation order (S# stable)
    conflicts: tuple[ConflictSet, ...]
    answer_plan: AnswerPlan
    budget: BudgetResult
    observability: GuardObservability


def build_guard_plan(
    selection: list[SelectedEvidence],
    *,
    query: str,
    budget_chars: int,
) -> GuardPlan:
    """Turn ``selected`` evidence into a fully-processed Guard plan.

    Order: build cards -> classify P1/P2/P3 -> group + neighbour-overlap dedup
    -> detect conflicts -> apply budget -> build Answer Plan -> observability.
    The original ``source_no`` (S#) is preserved on every card so citations
    stay stable; only presentation order and retention are governed by the
    priority/budget.
    """
    # 1. cards (only P1..P3 candidates; P4 history handled by the caller)
    cards: list[EvidenceCard] = []
    for item in selection:
        prio, signal = classify(item.candidate.content, query)
        cards.append(
            EvidenceCard(
                source_no=item.source_no,
                chunk_id=item.candidate.chunk_id,
                document_id=item.candidate.document_id,
                document_name=item.candidate.document_name,
                heading=item.candidate.heading,
                content=item.candidate.content,
                content_hash=item.candidate.content_hash,
                priority=prio,
                signal=signal or None,
            )
        )
    # 2. group + neighbour-overlap dedup (same document+heading, high Jaccard)
    by_group: dict[tuple[str, str], list[EvidenceCard]] = {}
    for card in cards:
        by_group.setdefault(_topic_key(card), []).append(card)
    deduped: list[EvidenceCard] = []
    for group in by_group.values():
        group.sort(key=lambda c: c.source_no)
        kept: list[EvidenceCard] = []
        for card in group:
            if kept and _overlap(kept[-1].content, card.content) >= 0.85:
                # keep the higher-priority / more complete of the two
                if card.priority == P1 and kept[-1].priority != P1:
                    kept[-1] = card
                continue
            kept.append(card)
        deduped.extend(kept)
    cards = deduped
    # 3. conflicts
    conflicts = detect_conflicts(cards)
    # 4. budget
    budget = apply_budget(cards, budget_chars)
    kept = list(budget.kept)
    # 5. answer plan
    plan = build_answer_plan(kept, conflicts)
    # 6. observability
    obs = GuardObservability(
        guard_triggered=True,
        key_rule_count=sum(1 for c in kept if c.priority == P1),
        conflict_count=len(conflicts),
        budget_trimmed_sources=tuple(sorted(c.source_no for c in budget.trimmed)),
        budget_fit=budget.fit,
        answer_plan_source_ids=plan.source_ids(),
    )
    return GuardPlan(
        cards=tuple(kept),
        conflicts=conflicts,
        answer_plan=plan,
        budget=budget,
        observability=obs,
    )


@dataclass(frozen=True)
class GuardObservability:
    """Minimal observable info only — never full prompt / sensitive body."""

    guard_triggered: bool
    key_rule_count: int
    conflict_count: int
    budget_trimmed_sources: tuple[int, ...]
    budget_fit: bool
    answer_plan_source_ids: frozenset[int]


def build_answer_plan(
    cards: list[EvidenceCard], conflicts: tuple[ConflictSet, ...]
) -> AnswerPlan:
    """Must-cover points: every P1 rule, every conflict set, then key facts.

    Only labeled points + the Source IDs that substantiate each. No reasoning.
    """
    points: list[AnswerPoint] = []
    p1 = [c for c in cards if c.priority == P1]
    for card in p1:
        label = f"关键规则({card.signal or 'rule'})"
        points.append(AnswerPoint(label=label, source_ids=(card.source_no,)))
    for conflict in conflicts:
        ids = tuple(c.source_no for c in conflict.cards)
        points.append(
            AnswerPoint(label=f"冲突({conflict.dimension})", source_ids=ids)
        )
    p2 = [c for c in cards if c.priority == P2]
    for card in p2[:3]:
        points.append(
            AnswerPoint(label="直接事实", source_ids=(card.source_no,))
        )
    return AnswerPlan(points=tuple(points))
