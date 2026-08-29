"""Deterministic chunk IDs and the frozen v0.6 hybrid index configuration.

The config hash is computed over canonical UTF-8 JSON with sorted keys and
compact separators. It never contains API keys, URLs, workspace IDs, hosts,
paths, timestamps or retrieval Top-K/RRF parameters: any change to
model/parser/chunker/BM25 parameters produces a different hash and therefore
a different Qdrant collection.

The BM25 options constructor is the single immutable source shared by
document indexing and query retrieval — document and query options can never
drift apart. Options are emitted as plain dicts (not the qdrant-client model)
so they pass through verbatim: the frozen server (Qdrant 1.18.2) predates
the `{"type": "none"}` Disabled stemmer variant and only accepts the
language-neutral `language: "none"` form, which disables stemming and the
default language stopwords exactly like the frozen semantics require.
"""

import hashlib
import json
import re
import uuid
from typing import Any

from qdrant_client.models import Document

from app.core.config import Settings

PARSER_VERSION = "text-structure-v1"
CHUNK_STRATEGY = "structure-recursive"
CHUNK_STRATEGY_VERSION = "1"
EMBEDDING_PROVIDER = "dashscope"
DENSE_DISTANCE = "COSINE"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "bm25"
SPARSE_ALGORITHM = "QDRANT_BM25"
SPARSE_MODEL = "qdrant/bm25"
SPARSE_TOKENIZER = "multilingual"
SPARSE_LOWERCASE = True
SPARSE_ASCII_FOLDING = False
SPARSE_STEMMER = "NONE"
SPARSE_STOPWORDS = "NONE"
MODEL_SLUG = "qwen3-7"  # frozen model qwen3.7-text-embedding short slug

# Qdrant server versions: qdrant/bm25 inference requires >= 1.15.3
QDRANT_BM25_MIN_SERVER_VERSION = (1, 15, 3)


class IndexConfigError(Exception):
    """Safe, permanent configuration failure (e.g. illegal collection name)."""

    def __init__(self, code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message


def build_index_config(settings: Settings) -> dict[str, Any]:
    """Canonical index configuration for the frozen v0.6 hybrid parameters."""
    return {
        "embedding_provider": EMBEDDING_PROVIDER,
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
        "dense_distance": DENSE_DISTANCE,
        "dense_vector_name": DENSE_VECTOR_NAME,
        "sparse_vector_name": SPARSE_VECTOR_NAME,
        "sparse_algorithm": SPARSE_ALGORITHM,
        "sparse_model": settings.qdrant_bm25_model,
        "sparse_tokenizer": settings.qdrant_bm25_tokenizer,
        "sparse_lowercase": SPARSE_LOWERCASE,
        "sparse_ascii_folding": SPARSE_ASCII_FOLDING,
        "sparse_stemmer": SPARSE_STEMMER,
        "sparse_stopwords": SPARSE_STOPWORDS,
        "bm25_k": settings.qdrant_bm25_k,
        "bm25_b": settings.qdrant_bm25_b,
        "bm25_avg_len": settings.qdrant_bm25_avg_len,
        "parser_version": PARSER_VERSION,
        "chunk_strategy": CHUNK_STRATEGY,
        "chunk_strategy_version": CHUNK_STRATEGY_VERSION,
        "chunk_target_chars": settings.document_chunk_target_chars,
        "chunk_max_chars": settings.document_chunk_max_chars,
        "chunk_min_chars": settings.document_chunk_min_chars,
        "chunk_overlap_chars": settings.document_chunk_overlap_chars,
    }


def config_hash_of(config: dict[str, Any]) -> str:
    canonical = json.dumps(
        config, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def index_version_name(config_hash: str) -> str:
    return f"hybrid-{MODEL_SLUG}-bm25-{config_hash[:12]}"


def validate_collection_prefix(prefix: str) -> str:
    if not prefix or not re.fullmatch(r"[A-Za-z0-9_-]+", prefix) or len(prefix) > 120:
        raise IndexConfigError(
            "QDRANT_COLLECTION_PREFIX_INVALID", "Qdrant Collection 前缀不合法"
        )
    return prefix


def qdrant_collection_name(prefix: str, config_hash: str) -> str:
    safe_prefix = validate_collection_prefix(prefix)
    return f"{safe_prefix}_hybrid_{config_hash[:16]}"


def build_bm25_options(settings: Settings) -> dict[str, Any]:
    """Frozen BM25 options shared by indexing and retrieval (single source).

    `multilingual` handles Chinese and mixed-language text; `language: "none"`
    with an empty stopword set disables stemming and stopword removal so model
    numbers, negations, conditionals and exception words stay intact. This is
    the language-neutral form the frozen server (1.18.2) accepts — the newer
    `stemmer: {"type": "none"}` form is rejected by it. IDF is computed by
    Qdrant at the collection/shard level and applied at query time.
    """
    return {
        "k": settings.qdrant_bm25_k,
        "b": settings.qdrant_bm25_b,
        "avg_len": settings.qdrant_bm25_avg_len,
        "tokenizer": "multilingual",
        "lowercase": SPARSE_LOWERCASE,
        "ascii_folding": SPARSE_ASCII_FOLDING,
        "language": "none",
        "stopwords": {"languages": [], "custom": []},
    }


def bm25_document(text: str, settings: Settings) -> Document:
    """Qdrant `qdrant/bm25` Document input for both upsert and query."""
    return Document(
        text=text,
        model=settings.qdrant_bm25_model,
        options=build_bm25_options(settings),
    )


def chunk_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def chunk_point_id(
    document_id: str, config_hash: str, chunk_index: int, content_hash: str
) -> str:
    """Stable Qdrant Point ID: same doc+config+index+hash always yields the same UUID."""
    namespace = uuid.UUID(document_id)
    name = f"{config_hash}:{chunk_index}:{content_hash}"
    return str(uuid.uuid5(namespace, name))
