"""DashScope Dense Embedding provider over the native HTTP API (v0.5/v0.6).

Frozen contract: `qwen3.7-text-embedding`, 1024 dimensions, dense output,
`text_type=document` for documents and `text_type=query` (with the frozen
query instruct) for single retrieval queries, 1-20 texts per request
preserving input order. Uses `httpx.AsyncClient` only — no DashScope/OpenAI
SDK. The provider performs a single attempt per call; the worker's
persistent-job retry is the main retry boundary, so provider-level retries
can never multiply call volume.

Nothing sensitive is ever logged: no document text, no query, no vectors, no
API key, no base URL/workspace ID, no full upstream response bodies. Only
local status class, HTTP status and exception type may appear in logs.
"""

import json
import logging
import math
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 60


def _parse_retry_after(value: str | None) -> float | None:
    """Respect a legal Retry-After but cap it to a reasonable upper bound."""
    if not value:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    if seconds < 0 or not math.isfinite(seconds):
        return None
    return min(seconds, _MAX_RETRY_AFTER_SECONDS)


class EmbeddingError(Exception):
    """Safe embedding failure carrying a stable code and retry class."""

    def __init__(
        self,
        code: str,
        safe_message: str,
        *,
        retryable: bool,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: tuple[tuple[float, ...], ...]
    usage: dict[str, int]


class DashScopeEmbeddingProvider:
    def __init__(
        self,
        *,
        api_key: str,
        endpoint_url: str,
        model: str,
        dimensions: int,
        batch_size: int,
        timeout_seconds: float,
        query_instruct: str = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._endpoint_url = endpoint_url
        self._model = model
        self._dimensions = dimensions
        self._batch_size = max(1, min(batch_size, 20))
        self._timeout = timeout_seconds
        self._query_instruct = query_instruct
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed_query(self, text: str) -> EmbeddingResult:
        """Embed exactly one non-empty retrieval query (text_type=query).

        The query instruct is sent only on query requests and never enters
        document requests. The query text is used in memory only and is never
        logged.
        """
        if not text or not text.strip():
            raise EmbeddingError(
                "EMBEDDING_EMPTY_INPUT", "查询文本为空", retryable=False
            )
        vectors, usage = await self._embed_batch(
            [text],
            text_type="query",
            instruct=self._query_instruct,
        )
        return EmbeddingResult(vectors=tuple(vectors), usage=usage)

    async def embed_texts(self, texts: list[str]) -> EmbeddingResult:
        """Embed 1..batch_size texts per request, restoring input order.

        The caller (INDEX handler) drives the batch loop so it can renew the
        worker lease between batches; this method exists for the same contract
        in a single call.
        """
        if not texts:
            raise EmbeddingError(
                "EMBEDDING_EMPTY_INPUT", "Embedding 输入为空", retryable=False
            )
        vectors: list[tuple[float, ...] | None] = [None] * len(texts)
        usage_total = 0
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            batch_vectors, batch_usage = await self.embed_batch(batch)
            for offset, vector in enumerate(batch_vectors):
                vectors[start + offset] = vector
            usage_total += int(batch_usage.get("total_tokens", 0))
        if any(v is None for v in vectors):
            raise EmbeddingError(
                "EMBEDDING_BAD_RESPONSE", "Embedding 返回不完整", retryable=False
            )
        clean_vectors: list[tuple[float, ...]] = []
        for candidate in vectors:
            if candidate is not None:
                clean_vectors.append(candidate)
        return EmbeddingResult(
            vectors=tuple(clean_vectors),
            usage={"total_tokens": usage_total},
        )

    async def embed_batch(
        self, texts: list[str]
    ) -> tuple[list[tuple[float, ...]], dict[str, int]]:
        """One native API request for 1..batch_size texts (lease-friendly).

        The handler calls this per batch and renews the worker lease between
        batches, so long documents never outlive the lease inside a batch
        loop.
        """
        if not texts or len(texts) > self._batch_size:
            raise EmbeddingError(
                "EMBEDDING_BAD_BATCH", "Embedding 批次大小非法", retryable=False
            )
        return await self._embed_batch(texts, text_type="document")

    async def _embed_batch(
        self,
        texts: list[str],
        *,
        text_type: str,
        instruct: str | None = None,
    ) -> tuple[list[tuple[float, ...]], dict[str, int]]:
        payload: dict[str, Any] = {
            "model": self._model,
            "input": {"texts": texts},
            "parameters": {
                "dimension": self._dimensions,
                "output_type": "dense",
                "text_type": text_type,
            },
        }
        if instruct:
            payload["instruct"] = instruct
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._client.post(
                self._endpoint_url,
                headers=headers,
                content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            )
        except httpx.TimeoutException as exc:
            logger.warning("embedding failure: class=timeout exception_type=%s", type(exc).__name__)
            raise EmbeddingError(
                "EMBEDDING_TIMEOUT", "Embedding 服务超时", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("embedding failure: class=network exception_type=%s", type(exc).__name__)
            raise EmbeddingError(
                "EMBEDDING_UNAVAILABLE", "Embedding 服务暂不可用", retryable=True
            ) from exc

        status = response.status_code
        if status in _RETRYABLE_HTTP_STATUSES:
            logger.warning("embedding failure: class=http_retryable status=%s", status)
            raise EmbeddingError(
                "EMBEDDING_RATE_LIMITED" if status == 429 else "EMBEDDING_UNAVAILABLE",
                "Embedding 服务暂时不可用" if status != 429 else "Embedding 请求被限流",
                retryable=True,
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if status >= 400:
            logger.warning("embedding failure: class=http_permanent status=%s", status)
            code = "EMBEDDING_AUTH_FAILED" if status in (401, 403) else "EMBEDDING_BAD_REQUEST"
            raise EmbeddingError(code, "Embedding 请求被拒绝", retryable=False)

        try:
            body = response.json()
        except ValueError as exc:
            logger.warning("embedding failure: class=bad_json status=%s", status)
            raise EmbeddingError(
                "EMBEDDING_BAD_RESPONSE", "Embedding 响应无法解析", retryable=False
            ) from exc
        return self._parse_batch_body(body, len(texts))

    def _parse_batch_body(
        self, body: dict[str, Any], expected_count: int
    ) -> tuple[list[tuple[float, ...]], dict[str, int]]:
        output = body.get("output")
        if not isinstance(output, dict):
            raise EmbeddingError(
                "EMBEDDING_BAD_RESPONSE", "Embedding 响应结构非法", retryable=False
            )
        embeddings = output.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != expected_count:
            raise EmbeddingError(
                "EMBEDDING_BAD_RESPONSE", "Embedding 结果数量不一致", retryable=False
            )
        by_index: dict[int, list[float]] = {}
        for item in embeddings:
            if not isinstance(item, dict):
                raise EmbeddingError(
                    "EMBEDDING_BAD_RESPONSE", "Embedding 结果结构非法", retryable=False
                )
            index = item.get("text_index")
            embedding = item.get("embedding")
            if not isinstance(index, int) or not isinstance(embedding, list):
                raise EmbeddingError(
                    "EMBEDDING_BAD_RESPONSE", "Embedding 结果结构非法", retryable=False
                )
            if len(embedding) != self._dimensions:
                raise EmbeddingError(
                    "EMBEDDING_DIMENSION_MISMATCH", "Embedding 维度与配置不一致", retryable=False
                )
            clean: list[float] = []
            for value in embedding:
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise EmbeddingError(
                        "EMBEDDING_BAD_RESPONSE", "Embedding 向量元素非法", retryable=False
                    )
                number = float(value)
                if not math.isfinite(number):
                    raise EmbeddingError(
                        "EMBEDDING_BAD_RESPONSE", "Embedding 向量包含非法数值", retryable=False
                    )
                clean.append(number)
            by_index[index] = clean
        if sorted(by_index) != list(range(expected_count)):
            raise EmbeddingError(
                "EMBEDDING_BAD_RESPONSE", "Embedding 索引不完整", retryable=False
            )
        usage = output.get("usage")
        safe_usage: dict[str, int] = {}
        if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
            safe_usage["total_tokens"] = usage["total_tokens"]
        return [tuple(by_index[i]) for i in range(expected_count)], safe_usage
