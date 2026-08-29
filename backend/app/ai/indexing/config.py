"""Deterministic chunk IDs and the frozen v0.5 index configuration.

The config hash is computed over canonical UTF-8 JSON with sorted keys and
compact separators. It never contains API keys, URLs, workspace IDs, hosts,
paths or timestamps: any change to model/parser/chunker parameters produces a
different hash and therefore a different Qdrant collection.
"""

import hashlib
import json
import re
import uuid
from typing import Any

from app.core.config import Settings

PARSER_VERSION = "text-structure-v1"
CHUNK_STRATEGY = "structure-recursive"
CHUNK_STRATEGY_VERSION = "1"
EMBEDDING_PROVIDER = "dashscope"
DENSE_DISTANCE = "COSINE"
SPARSE_ALGORITHM = "NONE"
SPARSE_TOKENIZER = "NONE"
MODEL_SLUG = "qwen3-7"  # frozen model qwen3.7-text-embedding short slug


class IndexConfigError(Exception):
    """Safe, permanent configuration failure (e.g. illegal collection name)."""

    def __init__(self, code: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message


def build_index_config(settings: Settings) -> dict[str, Any]:
    """Canonical index configuration for the frozen v0.5 parameters."""
    return {
        "embedding_provider": EMBEDDING_PROVIDER,
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
        "dense_distance": DENSE_DISTANCE,
        "parser_version": PARSER_VERSION,
        "chunk_strategy": CHUNK_STRATEGY,
        "chunk_strategy_version": CHUNK_STRATEGY_VERSION,
        "chunk_target_chars": settings.document_chunk_target_chars,
        "chunk_max_chars": settings.document_chunk_max_chars,
        "chunk_min_chars": settings.document_chunk_min_chars,
        "chunk_overlap_chars": settings.document_chunk_overlap_chars,
        "sparse_algorithm": SPARSE_ALGORITHM,
        "sparse_tokenizer": SPARSE_TOKENIZER,
    }


def config_hash_of(config: dict[str, Any]) -> str:
    canonical = json.dumps(
        config, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def index_version_name(config_hash: str) -> str:
    return f"dense-{MODEL_SLUG}-{config_hash[:12]}"


def validate_collection_prefix(prefix: str) -> str:
    if not prefix or not re.fullmatch(r"[A-Za-z0-9_-]+", prefix) or len(prefix) > 120:
        raise IndexConfigError(
            "QDRANT_COLLECTION_PREFIX_INVALID", "Qdrant Collection 前缀不合法"
        )
    return prefix


def qdrant_collection_name(prefix: str, config_hash: str) -> str:
    safe_prefix = validate_collection_prefix(prefix)
    return f"{safe_prefix}_dense_{config_hash[:16]}"


def chunk_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def chunk_point_id(
    document_id: str, config_hash: str, chunk_index: int, content_hash: str
) -> str:
    """Stable Qdrant Point ID: same doc+config+index+hash always yields the same UUID."""
    namespace = uuid.UUID(document_id)
    name = f"{config_hash}:{chunk_index}:{content_hash}"
    return str(uuid.uuid5(namespace, name))
