"""Qwen chat provider over the OpenAI-compatible streaming API (v0.7).

Uses the existing `httpx` runtime dependency — no OpenAI SDK. One POST to
`<base>/chat/completions` with `stream=true`, `stream_options.include_usage`,
`enable_thinking=false`, temperature and max_tokens from settings. The
provider yields content deltas; usage, finish reason and latency are written
into the caller-provided result holder when the stream ends normally.
`reasoning_content` is never read into logs, storage or the API.

The provider never retries: after the first visible delta the model must
never be called again to splice a second answer. Cancellation closes the
upstream response/client so no background generation task survives.

Logs contain only provider/model names, HTTP status classes, exception
types, run IDs and durations — never URLs, headers, request/response bodies
or the API key.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


class QwenProviderError(Exception):
    """Safe LLM failure carrying a stable code and retry class."""

    def __init__(self, code: str, safe_message: str, *, retryable: bool) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retryable = retryable


@dataclass(frozen=True)
class QwenStreamResult:
    content: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None
    first_token_latency_ms: int | None
    total_latency_ms: int | None


class QwenChatProvider:
    def __init__(
        self,
        *,
        api_key: str,
        endpoint_url: str,
        model: str,
        temperature: float,
        max_output_tokens: int,
        connect_timeout_seconds: float,
        read_timeout_seconds: float,
        max_retries: int = 0,
        retry_base_seconds: float = 1.0,
        retry_max_seconds: float = 4.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._endpoint_url = endpoint_url
        self._model = model
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._max_retries = max_retries
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=connect_timeout_seconds,
                read=read_timeout_seconds,
                write=connect_timeout_seconds,
                pool=connect_timeout_seconds,
            )
        )

    @property
    def model(self) -> str:
        return self._model

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        run_id: str,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> QwenStreamResult:
        """Non-streaming completion (used by query rewrite). Never retried."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "temperature": self._temperature if temperature is None else temperature,
            "max_tokens": (
                self._max_output_tokens if max_output_tokens is None else max_output_tokens
            ),
            "enable_thinking": False,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        started = time.monotonic()
        try:
            response = await self._client.post(
                self._endpoint_url,
                headers=headers,
                content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            )
            if response.status_code >= 400:
                raise self._classify_status(response.status_code)
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise QwenProviderError(
                    "LLM_INVALID_RESPONSE", "模型响应异常", retryable=False
                )
            choice = choices[0]
            content = ((choice.get("message") or {}).get("content") or "").strip()
            usage = data.get("usage") or {}
            return QwenStreamResult(
                content=content,
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                finish_reason=choice.get("finish_reason"),
                first_token_latency_ms=None,
                total_latency_ms=int((time.monotonic() - started) * 1000),
            )
        except QwenProviderError:
            raise
        except httpx.HTTPError as exc:
            logger.warning(
                "qwen complete failure: run_id=%s class=network exception_type=%s",
                run_id,
                type(exc).__name__,
            )
            raise QwenProviderError(
                "LLM_UNAVAILABLE", "模型服务暂不可用", retryable=True
            ) from exc
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "qwen complete failure: run_id=%s class=protocol exception_type=%s",
                run_id,
                type(exc).__name__,
            )
            raise QwenProviderError(
                "LLM_INVALID_RESPONSE", "模型响应异常", retryable=False
            ) from exc

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        run_id: str,
        result_holder: list[QwenStreamResult],
    ) -> AsyncIterator[str]:
        """Yield content deltas; fill `result_holder[0]` on normal completion.

        Raise QwenProviderError on any failure; the holder stays empty then.
        Retry only occurs for retryable failures (timeout/429/5xx/network) that
        happen BEFORE the first visible content delta. Once any delta has been
        emitted the stream must never be re-called to splice a second answer.
        """
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
            "enable_thinking": False,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        started = time.monotonic()
        first_token_at: float | None = None
        content_parts: list[str] = []
        input_tokens: int | None = None
        output_tokens: int | None = None
        finish_reason: str | None = None
        self._emitted_any = False

        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                async with self._client.stream(
                    "POST",
                    self._endpoint_url,
                    headers=headers,
                    content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                ) as response:
                    status = response.status_code
                    if status >= 400:
                        error = self._classify_status(status)
                        if self._should_attempt_retry(error, attempt, attempts):
                            await self._sleep_backoff(attempt)
                            continue
                        raise error
                    async for item in self._iter_sse_events(response):
                        kind, value = item
                        if kind == "delta":
                            self._emitted_any = True
                            if first_token_at is None:
                                first_token_at = time.monotonic()
                            content_parts.append(value)
                            yield value
                        elif kind == "usage":
                            input_tokens = value.get("prompt_tokens")
                            output_tokens = value.get("completion_tokens")
                        elif kind == "finish":
                            finish_reason = value
                # 正常结束当前连接；标记完成以跳出重试循环
                break
            except QwenProviderError as exc:
                if self._should_attempt_retry(exc, attempt, attempts):
                    await self._sleep_backoff(attempt)
                    continue
                raise
            except httpx.TimeoutException as exc:
                logger.warning(
                    "qwen failure: run_id=%s class=timeout exception_type=%s",
                    run_id,
                    type(exc).__name__,
                )
                error = QwenProviderError("LLM_TIMEOUT", "模型响应超时", retryable=True)
                if self._should_attempt_retry(error, attempt, attempts):
                    await self._sleep_backoff(attempt)
                    continue
                raise error from exc
            except httpx.HTTPError as exc:
                logger.warning(
                    "qwen failure: run_id=%s class=network exception_type=%s",
                    run_id,
                    type(exc).__name__,
                )
                error = QwenProviderError(
                    "LLM_UNAVAILABLE", "模型服务暂不可用", retryable=True
                )
                if self._should_attempt_retry(error, attempt, attempts):
                    await self._sleep_backoff(attempt)
                    continue
                raise error from exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "qwen failure: run_id=%s class=protocol exception_type=%s",
                    run_id,
                    type(exc).__name__,
                )
                raise QwenProviderError(
                    "LLM_INVALID_RESPONSE", "模型响应异常", retryable=False
                ) from exc

        total_ms = int((time.monotonic() - started) * 1000)
        first_ms = (
            int((first_token_at - started) * 1000) if first_token_at is not None else None
        )
        result_holder.append(
            QwenStreamResult(
                content="".join(content_parts),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                finish_reason=finish_reason,
                first_token_latency_ms=first_ms,
                total_latency_ms=total_ms,
            )
        )

    def _should_attempt_retry(
        self, error: QwenProviderError, attempt: int, attempts: int
    ) -> bool:
        """Retry only retryable failures before any delta, within the attempt cap."""
        return (
            error.retryable
            and not self._emitted_any
            and attempt < attempts - 1
        )

    async def _sleep_backoff(self, attempt: int) -> None:
        import random

        cap = self._retry_base_seconds * (2 ** attempt)
        delay = min(cap, self._retry_max_seconds)
        await asyncio.sleep(delay * (0.5 + random.random() * 0.5))

    async def _iter_sse_events(
        self, response: httpx.Response
    ) -> AsyncIterator[tuple[str, Any]]:
        """Consume the upstream SSE stream; yields ('delta'|'usage'|'finish', value)."""
        buffer = ""
        async for raw_chunk in response.aiter_bytes():
            buffer += raw_chunk.decode("utf-8", errors="ignore")
            while True:
                newline = buffer.find("\n")
                if newline < 0:
                    break
                line = buffer[:newline].rstrip("\r")
                buffer = buffer[newline + 1 :]
                event = self._parse_line(line)
                if event is not None:
                    yield event
        if buffer.strip():
            event = self._parse_line(buffer)
            if event is not None:
                yield event

    def _parse_line(self, line: str) -> tuple[str, Any] | None:
        """Parse one SSE line into (kind, value); None means skip (comment/blank)."""
        if not line.startswith("data:"):
            return None
        data = line[len("data:") :].lstrip()
        if not data or data == "[DONE]":
            return None
        try:
            payload = json.loads(data)
        except ValueError:
            return None
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            usage = payload.get("usage")
            if isinstance(usage, dict):
                return ("usage", usage)
            return None
        first = choices[0]
        if not isinstance(first, dict):
            return None
        finish = first.get("finish_reason")
        if isinstance(finish, str) and finish:
            return ("finish", finish)
        delta = first.get("delta")
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                return ("delta", content)
        return None

    def _classify_status(self, status: int) -> QwenProviderError:
        if status in (401, 403):
            logger.warning("qwen failure: class=auth status=%s", status)
            return QwenProviderError(
                "LLM_AUTH_ERROR", "模型鉴权失败", retryable=False
            )
        if status == 429:
            logger.warning("qwen failure: class=rate_limited status=%s", status)
            return QwenProviderError(
                "LLM_RATE_LIMITED", "模型请求被限流", retryable=True
            )
        if status in _RETRYABLE_HTTP_STATUSES:
            logger.warning("qwen failure: class=http_retryable status=%s", status)
            return QwenProviderError(
                "LLM_UNAVAILABLE", "模型服务暂不可用", retryable=True
            )
        logger.warning("qwen failure: class=http_permanent status=%s", status)
        return QwenProviderError(
            "LLM_INVALID_RESPONSE", "模型请求被拒绝", retryable=False
        )
