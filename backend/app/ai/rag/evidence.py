"""Evidence Gate and selector (v0.7 §6): pure functions over retrieval candidates.

RRF only orders candidates — it is never used as a similarity or relevance
threshold. Gating input is the v0.6 `RetrievalResult.candidates`. Strong
anchors (alphanumeric model numbers containing ASCII digits, and
`number + unit`) must all be preserved verbatim in the candidate text;
lexical coverage uses ASCII tokens plus Chinese character bigrams after
removing the frozen stopword list.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.ai.retrieval.models import Candidate

_ALPHANUM_WITH_DIGIT = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z0-9]*[0-9][A-Za-z0-9._/-]*)(?![A-Za-z0-9])"
)
_NUMBER_UNIT = re.compile(
    r"(\d+(?:\.\d+)?)\s*((?:%|元|天|日|月|年|小时|分钟|次|件|个)+)"
)
_ASCII_TOKEN = re.compile(r"[A-Za-z0-9]{2,}")
_HAN_RUN = re.compile(r"[\u4e00-\u9fff]+")

# 冻结停用词表：不得自行扩充
_LEXICAL_STOPWORDS = frozenset(
    {
        "请问", "一下", "什么", "怎么", "如何", "是否", "可以", "能否",
        "能够", "这个", "那个", "我的", "我们", "你们", "吗", "呢", "呀", "啊",
    }
)


def normalize_text(text: str) -> str:
    """NFKC + casefold + whitespace collapse (frozen normalization)."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def extract_strong_anchors(text: str) -> set[str]:
    """Anchors that must appear verbatim in evidence (models/numbers/units)."""
    normalized = normalize_text(text)
    anchors: set[str] = set()
    for match in _ALPHANUM_WITH_DIGIT.finditer(normalized):
        anchors.add(match.group(1))
    for match in _NUMBER_UNIT.finditer(normalized):
        anchors.add(f"{match.group(1)}{match.group(2)}")
    return anchors


def strong_anchors_preserved(query_anchors: set[str], candidate_text: str) -> bool:
    if not query_anchors:
        return True
    # 空白无关比较：查询“24 个月”与正文“24个月”视为同一锚点
    compact = normalize_text(candidate_text).replace(" ", "")
    return all(anchor in compact for anchor in query_anchors)


def extract_lexical_anchors(text: str) -> set[str]:
    """ASCII tokens (len >= 2) plus Chinese bigrams after stopword removal."""
    normalized = normalize_text(text)
    ascii_tokens = set(_ASCII_TOKEN.findall(normalized))
    cleaned = normalized
    for stopword in sorted(_LEXICAL_STOPWORDS, key=len, reverse=True):
        cleaned = cleaned.replace(stopword, "")
    bigrams: set[str] = set()
    for run in _HAN_RUN.findall(cleaned):
        if len(run) >= 2:
            for index in range(len(run) - 1):
                bigrams.add(run[index : index + 2])
    return ascii_tokens | bigrams


def lexical_anchor_coverage(query_anchors: set[str], candidate_text: str) -> float:
    """matched unique anchors / query unique anchors; 0 when no lexical anchors."""
    if not query_anchors:
        return 0.0
    compact = normalize_text(candidate_text).replace(" ", "")
    matched = sum(1 for anchor in query_anchors if anchor in compact)
    return matched / len(query_anchors)


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reason: str


class GateReason:
    PASSED = "PASSED"
    STRONG_ANCHOR_MISMATCH = "STRONG_ANCHOR_MISMATCH"
    LOW_RELEVANCE = "LOW_RELEVANCE"


def gate_candidate(
    candidate: Candidate,
    query_text: str,
    *,
    dense_min_score: float,
    lexical_anchor_coverage_threshold: float,
) -> GateResult:
    """A candidate passes only when all strong anchors survive and either the
    Dense score or the BM25 lexical coverage condition holds."""
    strong = extract_strong_anchors(query_text)
    if not strong_anchors_preserved(strong, candidate.content):
        return GateResult(False, GateReason.STRONG_ANCHOR_MISMATCH)
    if candidate.dense_score is not None and candidate.dense_score >= dense_min_score:
        return GateResult(True, GateReason.PASSED)
    if candidate.bm25_rank is not None:
        coverage = lexical_anchor_coverage(
            extract_lexical_anchors(query_text), candidate.content
        )
        if coverage >= lexical_anchor_coverage_threshold:
            return GateResult(True, GateReason.PASSED)
    return GateResult(False, GateReason.LOW_RELEVANCE)


@dataclass(frozen=True)
class SelectedEvidence:
    candidate: Candidate
    source_no: int  # 1-based; rendered as [S1]..[Sn]


@dataclass(frozen=True)
class EvidenceSelection:
    selected: tuple[SelectedEvidence, ...]
    dropped: tuple[tuple[Candidate, str], ...]  # (candidate, drop_reason)


class DropReason:
    LOW_RELEVANCE = "LOW_RELEVANCE"
    STRONG_ANCHOR_MISMATCH = "STRONG_ANCHOR_MISMATCH"
    DOCUMENT_CAP = "DOCUMENT_CAP"
    EVIDENCE_TOP_K_LIMIT = "EVIDENCE_TOP_K_LIMIT"


def select_evidence(
    candidates: list[Candidate],
    query_text: str,
    *,
    dense_min_score: float,
    lexical_anchor_coverage_threshold: float,
    final_evidence_top_k: int,
    final_evidence_per_document: int,
) -> EvidenceSelection:
    """Gate candidates in fused order; enforce per-document cap and top-K.

    Selected evidence keeps fused order and receives S1..Sn in that order.
    """
    selected: list[SelectedEvidence] = []
    dropped: list[tuple[Candidate, str]] = []
    per_document: dict[str, int] = {}
    for candidate in candidates:
        if len(selected) >= final_evidence_top_k:
            dropped.append((candidate, DropReason.EVIDENCE_TOP_K_LIMIT))
            continue
        gate = gate_candidate(
            candidate,
            query_text,
            dense_min_score=dense_min_score,
            lexical_anchor_coverage_threshold=lexical_anchor_coverage_threshold,
        )
        if not gate.passed:
            dropped.append((candidate, gate.reason))
            continue
        if per_document.get(candidate.document_id, 0) >= final_evidence_per_document:
            dropped.append((candidate, DropReason.DOCUMENT_CAP))
            continue
        per_document[candidate.document_id] = per_document.get(candidate.document_id, 0) + 1
        selected.append(
            SelectedEvidence(candidate=candidate, source_no=len(selected) + 1)
        )
    return EvidenceSelection(
        selected=tuple(selected),
        dropped=tuple(dropped),
    )
