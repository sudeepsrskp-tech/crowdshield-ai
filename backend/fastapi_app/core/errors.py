"""Domain exceptions and consistent JSON error handlers for the FastAPI layer."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("crowdshield.fastapi")


class AppError(Exception):
    """Base application error carrying a safe client-facing message and HTTP status code."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "app_error",
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.extra = dict(extra or {})


class UnauthorizedError(AppError):
    """Raised when authentication is missing or invalid (HTTP 401)."""

    def __init__(
        self,
        message: str = "Authentication required",
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message=message, status_code=401, code="unauthorized", extra=extra)


class ForbiddenError(AppError):
    """Raised when an authenticated caller lacks permission or prerequisites (HTTP 403)."""

    def __init__(
        self,
        message: str = "Access denied",
        code: str = "forbidden",
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message=message, status_code=403, code=code, extra=extra)


class BlockedAccountError(ForbiddenError):
    """Raised when a user account is under an active 6-hour security lockout (HTTP 403)."""

    def __init__(self, blocked_until_iso: str | None, remaining_seconds: int):
        super().__init__(
            message="Your account is blocked. Please try again later.",
            code="account_blocked",
            extra={
                "is_blocked": True,
                "blocked_until": blocked_until_iso,
                "remaining_seconds": max(int(remaining_seconds), 0),
            },
        )


class ConflictError(AppError):
    """Raised when uniqueness constraints prevent creating a duplicate resource (HTTP 409)."""

    def __init__(self, message: str = "Resource conflict"):
        super().__init__(message=message, status_code=409, code="conflict")


class NotFoundError(AppError):
    """Raised when a requested resource does not exist or is hidden (HTTP 404)."""

    def __init__(self, message: str = "Resource not found"):
        super().__init__(message=message, status_code=404, code="not_found")


class BusinessValidationError(AppError):
    """Raised when domain business rules reject an otherwise well-formed payload (HTTP 400)."""

    def __init__(
        self,
        message: str,
        code: str = "business_validation_error",
        status_code: int = 400,
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message=message, status_code=status_code, code=code, extra=extra)


class GatewayError(AppError):
    """Raised when payment gateway configuration is missing or external provider fails."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        code: str = "gateway_error",
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message=message, status_code=status_code, code=code, extra=extra)


class LLMUnavailableError(AppError):
    """Raised when LLM API credentials are unconfigured or the upstream provider times out."""

    def __init__(
        self,
        message: str = "LLM provider is not configured yet. Set LLM_API_KEY in backend/.env.",
        status_code: int = 503,
        code: str = "llm_not_configured",
    ):
        super().__init__(message=message, status_code=status_code, code=code)


class LLMResponseError(AppError):
    """Raised when an upstream LLM returns invalid or schema-noncompliant structured output."""

    def __init__(
        self,
        message: str = "LLM returned invalid structured output.",
        status_code: int = 502,
        code: str = "llm_invalid_response",
    ):
        super().__init__(message=message, status_code=status_code, code=code)


class DatabaseUnavailableError(AppError):
    """Raised when database connectivity fails without exposing SQL or credential internals."""

    def __init__(self, message: str = "Database service is temporarily unavailable"):
        super().__init__(message=message, status_code=503, code="database_unavailable")


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach predictable JSON exception responses to the FastAPI app instance."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        payload = {
            **exc.extra,
            "error": exc.message,
            "code": exc.code,
            "request_id": _request_id(request),
        }
        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": err.get("loc"),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        first_msg = sanitized_errors[0]["msg"] if sanitized_errors else "Invalid request payload"
        return JSONResponse(
            status_code=422,
            content={
                "error": first_msg,
                "code": "request_validation_error",
                "detail": sanitized_errors,
                "request_id": _request_id(request),
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = _request_id(request)
        logger.error("request_id=%s unhandled_exception=%s", req_id, type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error",
                "code": "internal_error",
                "request_id": req_id,
            },
        )
