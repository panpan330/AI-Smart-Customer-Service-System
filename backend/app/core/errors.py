"""Application error types and unified error handlers (D0 error envelope)."""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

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


class SessionNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "SESSION_NOT_FOUND",
            "会话不存在或无法访问",
            status_code=404,
            retryable=False,
        )


class MessageNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "MESSAGE_NOT_FOUND",
            "消息不存在或无法访问",
            status_code=404,
            retryable=False,
        )


class MessageNotFeedbackableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "MESSAGE_NOT_FEEDBACKABLE",
            "该消息当前不可反馈",
            status_code=409,
            retryable=False,
        )


class ForbiddenError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "FORBIDDEN",
            "无权访问该资源",
            status_code=403,
            retryable=False,
        )


class KnowledgeBaseNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "KNOWLEDGE_BASE_NOT_FOUND",
            "知识库不存在",
            status_code=404,
            retryable=False,
        )


class DocumentNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "DOCUMENT_NOT_FOUND",
            "文档不存在",
            status_code=404,
            retryable=False,
        )


class KnowledgeBaseAlreadyExistsError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "KNOWLEDGE_BASE_ALREADY_EXISTS",
            "同名知识库已存在",
            status_code=409,
            retryable=False,
        )


class DuplicateDocumentError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "DUPLICATE_DOCUMENT",
            "该知识库已存在相同内容的文档",
            status_code=409,
            retryable=False,
        )


class DocumentNotRetryableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "DOCUMENT_NOT_RETRYABLE",
            "该文档当前状态不可执行此操作",
            status_code=409,
            retryable=False,
        )


class InvalidResourceStateError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "INVALID_RESOURCE_STATE",
            "资源当前状态不允许该操作",
            status_code=409,
            retryable=False,
        )


class FileTooLargeError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "FILE_TOO_LARGE",
            "文件大小超过限制",
            status_code=413,
            retryable=False,
        )


class UnsupportedFileTypeError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "UNSUPPORTED_FILE_TYPE",
            "不支持的文件类型",
            status_code=415,
            retryable=False,
        )


class StorageUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "STORAGE_UNAVAILABLE",
            "存储服务暂不可用",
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

    @app.exception_handler(SQLAlchemyError)
    async def _handle_database_error(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        # 未被业务层处理的数据库异常（连接失败/超时/未知约束冲突等）
        # 统一为可重试的依赖错误，不透传 SQL、约束名或堆栈
        logger.error("dependency error: exception_type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content=_envelope(
                get_request_id(request),
                "DEPENDENCY_UNAVAILABLE",
                "依赖服务暂不可用",
                {},
                True,
            ),
        )


class IdempotencyKeyReusedError(AppError):
    """Same idempotency key with a different request hash."""

    def __init__(self) -> None:
        super().__init__(
            "IDEMPOTENCY_KEY_REUSED",
            "幂等键已被其他请求使用",
            status_code=409,
            retryable=False,
        )


class RequestInProgressError(AppError):
    """The same idempotency key already has an active run."""

    def __init__(self, run_id: str) -> None:
        super().__init__(
            "REQUEST_IN_PROGRESS",
            "该请求正在处理中",
            status_code=409,
            retryable=False,
            details={"run_id": run_id},
        )


class IdempotentRequestTerminalError(AppError):
    """The same idempotency key reached a terminal FAILED/CANCELLED state."""

    def __init__(self) -> None:
        super().__init__(
            "IDEMPOTENT_REQUEST_TERMINAL",
            "该请求已终止，请使用新的幂等键重试",
            status_code=409,
            retryable=False,
        )


class SessionBusyError(AppError):
    """Another active run already occupies the session."""

    def __init__(self) -> None:
        super().__init__(
            "SESSION_BUSY",
            "该会话正在生成回答",
            status_code=409,
            retryable=False,
        )


class KnowledgeBaseSelectionRequiredError(AppError):
    """More than one answerable knowledge base exists; selection is required."""

    def __init__(self) -> None:
        super().__init__(
            "KNOWLEDGE_BASE_SELECTION_REQUIRED",
            "存在多个可查询知识库，请指定知识库后重试",
            status_code=409,
            retryable=False,
        )


class DailyQuotaExceededError(AppError):
    """The user has already consumed today's daily question quota."""

    def __init__(self, limit: int, used: int) -> None:
        super().__init__(
            "DAILY_QUOTA_EXCEEDED",
            "今日提问次数已用完",
            status_code=429,
            retryable=False,
            details={"limit": limit, "used": used},
        )
