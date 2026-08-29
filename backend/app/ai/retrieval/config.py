"""Retrieval canonical config and version (v0.6 §2.5).

The retrieval config covers the query-role instruct, BM25 semantics, Top-K
and RRF parameters. It is hashed separately from the index config: retrieval
parameter changes produce a new `hybrid-rrf-<sha256[:12]>` version without
any vector rebuild, while the index config hash (which never contains
Top-K/RRF/query instruct) stays stable. Keys, URLs, workspace IDs, hosts and
paths are never part of either config.
"""

from typing import Any

from app.ai.indexing.config import (
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
    config_hash_of,
)
from app.core.config import Settings

RETRIEVAL_ALGORITHM = "hybrid-rrf"
RETRIEVAL_CONFIG_PREFIX = "hybrid-rrf"
DENSE_WEIGHT = 1.0
BM25_WEIGHT = 1.0
QUERY_PAYLOAD_FIELDS = [
    "chunk_id",
    "document_id",
    "knowledge_base_id",
    "index_version_id",
    "document_name",
    "chunk_index",
    "content",
    "content_hash",
    "heading",
]


def build_retrieval_config(settings: Settings) -> dict[str, Any]:
    """Canonical retrieval configuration for the frozen v0.6 baseline."""
    return {
        "algorithm": RETRIEVAL_ALGORITHM,
        "dense_vector_name": DENSE_VECTOR_NAME,
        "sparse_vector_name": SPARSE_VECTOR_NAME,
        "sparse_model": settings.qdrant_bm25_model,
        "sparse_tokenizer": settings.qdrant_bm25_tokenizer,
        "bm25_k": settings.qdrant_bm25_k,
        "bm25_b": settings.qdrant_bm25_b,
        "bm25_avg_len": settings.qdrant_bm25_avg_len,
        "dense_top_k": settings.dense_top_k,
        "bm25_top_k": settings.bm25_top_k,
        "fused_top_k": settings.fused_top_k,
        "rrf_k": settings.rrf_k,
        "dense_weight": DENSE_WEIGHT,
        "bm25_weight": BM25_WEIGHT,
        "query_instruct": settings.embedding_query_instruct,
    }


def retrieval_config_version(settings: Settings) -> str:
    config = build_retrieval_config(settings)
    return f"{RETRIEVAL_CONFIG_PREFIX}-{config_hash_of(config)[:12]}"
