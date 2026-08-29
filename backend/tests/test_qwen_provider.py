"""Qwen provider tests with a mocked HTTP stream (no real API)."""

import asyncio
import json

import httpx
import pytest

from app.ai.providers.qwen import QwenChatProvider, QwenProviderError, QwenStreamResult

ENDPOINT = "https://qwen.test.invalid/v1/chat/completions"


def _provider(handler, **kw) -> QwenChatProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return QwenChatProvider(
        api_key="sk-test",
        endpoint_url=ENDPOINT,
        model="qwen3.7-max",
        temperature=0.1,
        max_output_tokens=800,
        connect_timeout_seconds=5,
        read_timeout_seconds=90,
        client=client,
        **kw,
    )


def _sse_chunk(payload: dict) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


async def _collect(provider, messages=None) -> tuple[list[str], QwenStreamResult]:
    holder: list[QwenStreamResult] = []
    deltas: list[str] = []
    async for delta in provider.stream_chat(
        messages or [{"role": "user", "content": "q"}],
        run_id="run-1",
        result_holder=holder,
    ):
        deltas.append(delta)
    return deltas, holder[0]


class TestRequestContract:
    def test_endpoint_and_body(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["auth"] = request.headers.get("Authorization")
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, stream=httpx.ByteStream(b""))

        async def run() -> None:
            provider = _provider(handler)
            await _collect(provider)
            await provider.aclose()

        asyncio.run(run())
        assert captured["url"] == ENDPOINT
        assert captured["auth"] == "Bearer sk-test"
        body = captured["body"]
        assert body["model"] == "qwen3.7-max"
        assert body["stream"] is True
        assert body["stream_options"] == {"include_usage": True}
        assert body["temperature"] == 0.1
        assert body["max_tokens"] == 800
        assert body["enable_thinking"] is False


class TestStreamParsing:
    async def test_simple_stream(self):
        def handler(request: httpx.Request) -> httpx.Response:
            payload = [
                {"choices": [{"delta": {"content": "你"}}]},
                {"choices": [{"delta": {"content": "好"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2}},
            ]
            body = b"".join(_sse_chunk(p) for p in payload)
            body += b"data: [DONE]\n\n"
            return httpx.Response(200, stream=httpx.ByteStream(body))

        provider = _provider(handler)
        deltas, result = await _collect(provider)
        await provider.aclose()
        assert deltas == ["你", "好"]
        assert result.content == "你好"
        assert result.input_tokens == 3
        assert result.output_tokens == 2
        assert result.finish_reason == "stop"

    async def test_frames_arbitrarily_split(self):
        # 一个网络块多帧 / 一帧多块 / UTF-8 边界拆包
        raw = _sse_chunk({"choices": [{"delta": {"content": "中文字符"}}]})
        pieces = [raw[:3], raw[3:7], raw[7:]]

        class SplitStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                for piece in pieces:
                    yield piece

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=SplitStream())

        provider = _provider(handler)
        deltas, result = await _collect(provider)
        await provider.aclose()
        assert "".join(deltas) == "中文字符"

    async def test_usage_only_and_comments_ignored(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = (
                b": ping\n\n"
                + b"event: custom\n"
                + _sse_chunk({"choices": [{"delta": {"content": "A"}}]})
                + _sse_chunk(
                    {"choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
                )
            )
            return httpx.Response(200, stream=httpx.ByteStream(body))

        provider = _provider(handler)
        deltas, result = await _collect(provider)
        await provider.aclose()
        assert deltas == ["A"]
        assert result.input_tokens == 1
        assert result.output_tokens == 1

    async def test_reasoning_content_never_yielded(self):
        def handler(request: httpx.Request) -> httpx.Response:
            body = (
                _sse_chunk({"choices": [{"delta": {"reasoning_content": "秘密推理"}}]})
                + _sse_chunk({"choices": [{"delta": {"content": "可见回答"}}]})
            )
            return httpx.Response(200, stream=httpx.ByteStream(body))

        provider = _provider(handler)
        deltas, _ = await _collect(provider)
        await provider.aclose()
        assert deltas == ["可见回答"]


class TestErrors:
    async def test_401_auth_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="denied")

        provider = _provider(handler)
        with pytest.raises(QwenProviderError) as exc:
            await _collect(provider)
        assert exc.value.code == "LLM_AUTH_ERROR"
        assert exc.value.retryable is False
        await provider.aclose()

    async def test_429_rate_limited(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="slow down")

        provider = _provider(handler)
        with pytest.raises(QwenProviderError) as exc:
            await _collect(provider)
        assert exc.value.code == "LLM_RATE_LIMITED"
        assert exc.value.retryable is True
        await provider.aclose()

    async def test_5xx_unavailable(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="busy")

        provider = _provider(handler)
        with pytest.raises(QwenProviderError) as exc:
            await _collect(provider)
        assert exc.value.code == "LLM_UNAVAILABLE"
        assert exc.value.retryable is True
        await provider.aclose()

    async def test_timeout(self):
        provider = _provider(lambda request: httpx.Response(200, text=""))

        class _TimeoutStream:
            async def __aenter__(self):
                raise httpx.ReadTimeout("read timeout")

            async def __aexit__(self, *args):
                return False

        provider._client.stream = lambda *a, **k: _TimeoutStream()  # type: ignore[method-assign]
        with pytest.raises(QwenProviderError) as exc:
            await _collect(provider)
        assert exc.value.code == "LLM_TIMEOUT"
        assert exc.value.retryable is True
        await provider.aclose()

    async def test_empty_content(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=httpx.ByteStream(b"data: [DONE]\n\n"))

        provider = _provider(handler)
        deltas, result = await _collect(provider)
        await provider.aclose()
        assert deltas == []
        assert result.content == ""
        assert result.finish_reason is None

    async def test_cancel_closes_stream(self):
        started = asyncio.Event()

        class EndlessStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                started.set()
                while True:
                    yield b'data: {"choices": [{"delta": {"content": "x"}}]}' + b"\n\n"


                    await asyncio.sleep(0.01)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=EndlessStream())

        provider = _provider(handler)

        async def run() -> None:
            async for _ in provider.stream_chat(
                [{"role": "user", "content": "q"}],
                run_id="run-1",
                result_holder=[],
            ):
                await started.wait()
                raise asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await run()
        await asyncio.sleep(0.05)
        await provider.aclose()
        # 取消后无后台生成任务残留
        assert not any(t.get_name() == "qwen-stream" for t in asyncio.all_tasks())
