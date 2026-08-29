"""Application error types and unified error handlers (D0 error envelope)."""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.request_id import get_request_id

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application error rendered with the unified error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        self.details = details or {}


class InvalidCredentialsError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "INVALID_CREDENTIALS",
            "账号或密码错误",
            status_code=401,
            retryable=False,
        )


class UnauthorizedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "UNAUTHORIZED",
            "未授权或登录已失效",
            status_code=401,
            retryable=False,
        )


class AccountAlreadyExistsError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "ACCOUNT_ALREADY_EXISTS",
            "该账号已存在",
            status_code=409,
            retryable=False,
        )


class AuthNotConfiguredError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "AUTH_NOT_CONFIGURED",
            "认证服务未配置",
            status_code=503,
            retryable=True,
        )


def _envelope(
    request_id: str,
    code: str,
    message: str,
    details: dict[str, Any] | None,
    retryable: bool,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "retryable": retryable,
        },
        "request_id": request_id,
    }


def _safe_validation_fields(
    errors: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep only field path, stable reason code and safe numeric limits.

    Never expose Pydantic `input`, raw passwords, SecretStr values, the request
    body or unvetted `ctx` contents.
    """
    fields: list[dict[str, Any]] = []
    for err in errors:
        loc = err.get("loc", ())
        field = ".".join(str(part) for part in loc)
        reason = str(err.get("type", "validation_error"))
        entry: dict[str, Any] = {"field": field, "reason": reason}
        ctx = err.get("ctx")
        if isinstance(ctx, dict):
            limit = ctx.get("limit_value")
            if isinstance(limit, (int, float)):
                entry["limit"] = limit
        fields.append(entry)
    return fields


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.code == "UNAUTHORIZED" else None
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(
                get_request_id(request),
                exc.code,
                exc.message,
                exc.details,
                exc.retryable,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = _safe_validation_fields(exc.errors())
        return JSONResponse(
            status_code=422,
            content=_envelope(
                get_request_id(request),
                "VALIDATION_ERROR",
                "请求参数校验失败",
                {"fields": fields},
                False,
            ),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # 只记录异常类型，绝不记录异常消息或 traceback（可能含敏感信息）
        logger.error("unhandled error: exception_type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_envelope(
                get_request_id(request),
                "INTERNAL_ERROR",
                "服务器内部错误",
                {},
                False,
            ),
        )
