"""Internal retrieval result models (v0.6).

Contains branch hits, fused candidates and drop diagnostics only. Vectors,
queries, keys, URLs and raw upstream responses never appear here; payloads
carry only the whitelisted safe fields validated by the retriever.
"""

from dataclasses import dataclass, field


class DropReason:
    EXACT_CONTENT_DUPLICATE = "EXACT_CONTENT_DUPLICATE"
    FUSED_TOP_K_LIMIT = "FUSED_TOP_K_LIMIT"


@dataclass(frozen=True)
class BranchHit:
    """One validated hit from a single branch with its 1-based rank."""

    chunk_id: str
    score: float
    rank: int
    branch: str  # "dense" | "bm25"
    content: str
    content_hash: str
    document_id: str
    knowledge_base_id: str
    index_version_id: str
    chunk_index: int
    document_name: str
    heading: str | None


@dataclass(frozen=True)
class Candidate:
    """One fused, deduplicated candidate with both branch scores and ranks."""

    chunk_id: str
    content: str
    content_hash: str
    document_id: str
    knowledge_base_id: str
    index_version_id: str
    chunk_index: int
    document_name: str
    heading: str | None
    dense_score: float | None
    dense_rank: int | None
    bm25_score: float | None
    bm25_rank: int | None
    rrf_score: float
    fused_rank: int
    matched_branches: int


@dataclass(frozen=True)
class DroppedHit:
    """A hit removed by exact deduplication or the fused Top-K limit."""

    chunk_id: str
    drop_reason: str
    kept_chunk_id: str | None = None


@dataclass(frozen=True)
class RetrievalResult:
    """Full internal retrieval diagnostics; never persisted in v0.6."""

    retrieval_config_version: str
    index_version_id: str
    knowledge_base_id: str
    dense_hit_count: int
    bm25_hit_count: int
    union_count: int
    deduplicated_count: int
    candidates: tuple[Candidate, ...] = field(default=())
    dropped: tuple[DroppedHit, ...] = field(default=())
    timing_ms: dict[str, int] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
