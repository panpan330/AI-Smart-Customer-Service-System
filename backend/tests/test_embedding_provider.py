"""DashScope embedding provider tests using httpx.MockTransport (no real API)."""

import json

import httpx
import pytest

from app.ai.providers.embedding import (
    DashScopeEmbeddingProvider,
    EmbeddingError,
)

MODEL = "qwen3.7-text-embedding"
DIMENSIONS = 1024
ENDPOINT = "https://dashscope.test.invalid/api/v1/services/embeddings/text-embedding/text-embedding"


def _provider(handler, **kw) -> DashScopeEmbeddingProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return DashScopeEmbeddingProvider(
        api_key="sk-test-key",
        endpoint_url=ENDPOINT,
        model=MODEL,
        dimensions=DIMENSIONS,
        batch_size=kw.pop("batch_size", 20),
        timeout_seconds=30,
        client=client,
        **kw,
    )


def _vector(seed: int) -> list[float]:
    return [float(seed) for _ in range(DIMENSIONS)]


def _ok_body(texts: list[str]) -> dict:
    def seed(i: int) -> int:
        text = texts[i]
        if text.startswith("t") and text[1:].isdigit():
            return int(text[1:])
        return i

    return {
        "output": {
            "embeddings": [
                {"text_index": i, "embedding": _vector(seed(i))}
                for i in range(len(texts))
            ],
            "usage": {"total_tokens": len(texts) * 10},
        },
        "request_id": "req-test",
    }


class TestRequestContract:
    async def test_endpoint_headers_body(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["auth"] = request.headers.get("Authorization")
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json=_ok_body(["文本"]))

        provider = _provider(handler)
        result = await provider.embed_texts(["文本"])
        await provider.aclose()
        assert captured["url"] == ENDPOINT
        assert captured["auth"] == "Bearer sk-test-key"
        assert captured["body"]["model"] == MODEL
        assert captured["body"]["input"] == {"texts": ["文本"]}
        assert captured["body"]["parameters"] == {
            "dimension": 1024,
            "output_type": "dense",
            "text_type": "document",
        }
        assert result.vectors[0] == tuple(_vector(0))

    async def test_batching_and_order_restored(self):
        seen: list[list[str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            texts = json.loads(request.content)["input"]["texts"]
            seen.append(texts)
            return httpx.Response(200, json=_ok_body(texts))

        provider = _provider(handler, batch_size=2)
        texts = [f"t{i}" for i in range(5)]
        result = await provider.embed_texts(texts)
        await provider.aclose()
        assert seen == [["t0", "t1"], ["t2", "t3"], ["t4"]]
        assert [v[0] for v in result.vectors] == [0.0, 1.0, 2.0, 3.0, 4.0]
        assert result.usage["total_tokens"] == 5 * 10

    async def test_empty_input_rejected(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("must not be called")

        provider = _provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_texts([])
        assert exc.value.retryable is False


class TestResponseValidation:
    async def test_wrong_count_fails(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = _ok_body(["a", "b"])
            body["output"]["embeddings"] = body["output"]["embeddings"][:1]
            return httpx.Response(200, json=body)

        provider = _provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_texts(["a", "b"])
        assert exc.value.code == "EMBEDDING_BAD_RESPONSE"
        await provider.aclose()

    async def test_missing_index_fails(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = _ok_body(["a"])
            body["output"]["embeddings"][0]["text_index"] = 5
            return httpx.Response(200, json=body)

        provider = _provider(handler)
        with pytest.raises(EmbeddingError):
            await provider.embed_texts(["a"])
        await provider.aclose()

    async def test_wrong_dimension_fails(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = _ok_body(["a"])
            body["output"]["embeddings"][0]["embedding"] = [0.1, 0.2]
            return httpx.Response(200, json=body)

        provider = _provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_texts(["a"])
        assert exc.value.code == "EMBEDDING_DIMENSION_MISMATCH"
        await provider.aclose()

    async def test_nan_and_infinity_rejected(self):
        import math

        for bad in (math.nan, math.inf):
            def handler(request: httpx.Request, bad=bad) -> httpx.Response:
                body = _ok_body(["a"])
                body["output"]["embeddings"][0]["embedding"] = [bad, 0.0] + [0.0] * (DIMENSIONS - 2)
                # json.dumps 默认输出 NaN/Infinity（JSON 文本），客户端解析后由校验拒绝
                return httpx.Response(200, content=json.dumps(body).encode("utf-8"))

            provider = _provider(handler)
            with pytest.raises(EmbeddingError) as exc:
                await provider.embed_texts(["a"])
            assert exc.value.code == "EMBEDDING_BAD_RESPONSE"
            await provider.aclose()


class TestErrorClassification:
    async def _status(self, status: int, retry_after: str | None = None) -> tuple[str, bool]:
        def handler(request: httpx.Request) -> httpx.Response:
            headers = {"Retry-After": retry_after} if retry_after else {}
            return httpx.Response(status, headers=headers, json={"message": "x"})

        provider = _provider(handler)
        try:
            await provider.embed_texts(["a"])
            raise AssertionError("should raise")
        except EmbeddingError as exc:
            return exc.code, exc.retryable, exc.retry_after_seconds
        finally:
            await provider.aclose()

    async def test_permanent_4xx(self):
        for status in (400, 401, 403, 404):
            code, retryable, _ = await self._status(status)
            assert retryable is False, status
            if status in (401, 403):
                assert code == "EMBEDDING_AUTH_FAILED"
            else:
                assert code == "EMBEDDING_BAD_REQUEST"

    async def test_retryable_statuses(self):
        for status in (408, 429, 500, 502, 503, 504):
            code, retryable, _ = await self._status(status)
            assert retryable is True, status

    async def test_retry_after_capped(self):
        _, retryable, retry_after = await self._status(429, retry_after="99999")
        assert retryable is True
        assert retry_after == 60

    async def test_network_error_retryable(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom")

        provider = _provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_texts(["a"])
        assert exc.value.retryable is True
        await provider.aclose()

    async def test_timeout_retryable(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("slow")

        provider = _provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_texts(["a"])
        assert exc.value.code == "EMBEDDING_TIMEOUT"
        assert exc.value.retryable is True
        await provider.aclose()


class TestNoLeakage:
    async def test_error_messages_never_contain_sensitive_data(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"message": "secret upstream detail"})

        provider = _provider(handler)
        try:
            await provider.embed_texts(["敏感文档正文"])
        except EmbeddingError as exc:
            assert "secret upstream detail" not in exc.safe_message
            assert "sk-test-key" not in exc.safe_message
            assert "敏感文档正文" not in exc.safe_message
            assert "dashscope.test.invalid" not in exc.safe_message
        await provider.aclose()


class TestQueryEmbedding:
    def _query_provider(self, handler, **kw) -> DashScopeEmbeddingProvider:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return DashScopeEmbeddingProvider(
            api_key="sk-test-key",
            endpoint_url=ENDPOINT,
            model=MODEL,
            dimensions=DIMENSIONS,
            batch_size=20,
            timeout_seconds=30,
            query_instruct=kw.pop(
                "query_instruct",
                "Given a customer service question, retrieve relevant "
                "enterprise knowledge base passages.",
            ),
            client=client,
            **kw,
        )

    async def test_query_request_contract_exact(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json=_ok_body(["查询"]))

        provider = self._query_provider(handler)
        result = await provider.embed_query(" 如何退款  ")
        await provider.aclose()
        body = captured["body"]
        assert body["parameters"] == {
            "dimension": 1024,
            "output_type": "dense",
            "text_type": "query",
        }
        assert body["input"] == {"texts": [" 如何退款  "]}  # 原文传入，不做本地清洗
        assert body["instruct"] == (
            "Given a customer service question, retrieve relevant enterprise "
            "knowledge base passages."
        )
        assert len(result.vectors) == 1
        assert len(result.vectors[0]) == DIMENSIONS

    async def test_document_requests_never_send_instruct(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            assert "instruct" not in body
            return httpx.Response(200, json=_ok_body(["文本"]))

        provider = _provider(handler)
        await provider.embed_texts(["文本"])
        await provider.aclose()

    async def test_query_instruct_not_sent_when_empty(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            assert "instruct" not in body
            return httpx.Response(200, json=_ok_body(["q"]))

        provider = self._query_provider(handler, query_instruct="")
        await provider.embed_query("q")
        await provider.aclose()

    async def test_empty_query_rejected_without_request(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("must not be called")

        provider = self._query_provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_query("   ")
        assert exc.value.code == "EMBEDDING_EMPTY_INPUT"
        assert exc.value.retryable is False
        await provider.aclose()

    async def test_query_error_classification(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": "rate"})

        provider = self._query_provider(handler)
        with pytest.raises(EmbeddingError) as exc:
            await provider.embed_query("q")
        assert exc.value.retryable is True
        assert exc.value.code == "EMBEDDING_RATE_LIMITED"
        await provider.aclose()

    async def test_query_usage_and_validation(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_ok_body(["q"]))

        provider = self._query_provider(handler)
        result = await provider.embed_query("q")
        await provider.aclose()
        assert result.usage.get("total_tokens") == 10
