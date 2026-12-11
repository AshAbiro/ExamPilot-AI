"""Application exceptions and the single, consistent JSON error contract.

Every error response has the shape::

    {"error": {"code": "not_found", "message": "...", "request_id": "...", "details": [...]}}

Internal exception text and stack traces are logged server-side, never returned.
"""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.core.request_context import get_request_id

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for errors that map to a well-defined HTTP response."""

    status_code: int = HTTPStatus.INTERNAL_SERVER_ERROR
    code: str = "internal_error"
    default_message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Sequence[dict[str, Any]] | None = None,
        code: str | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.details = list(details) if details else None
        if code is not None:
            self.code = code  # a more specific machine-readable reason
        super().__init__(self.message)


class NotFoundError(AppError):
    status_code = HTTPStatus.NOT_FOUND
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = HTTPStatus.CONFLICT
    code = "conflict"
    default_message = "The request conflicts with existing data."


class PolicyViolationError(AppError):
    """A content-licensing or review-workflow rule would be broken."""

    status_code = HTTPStatus.CONFLICT
    code = "policy_violation"
    default_message = "The operation violates a content policy."


class AuthenticationError(AppError):
    status_code = HTTPStatus.UNAUTHORIZED
    code = "unauthorized"
    default_message = "Valid credentials are required."


class InvalidInputError(AppError):
    """Well-formed request whose values break a business rule (e.g. a weak password)."""

    status_code = HTTPStatus.UNPROCESSABLE_ENTITY
    code = "invalid_input"
    default_message = "The request contains invalid values."


class RateLimitedError(AppError):
    status_code = HTTPStatus.TOO_MANY_REQUESTS
    code = "rate_limited"
    default_message = "Too many requests. Try again later."


class PermissionDeniedError(AppError):
    status_code = HTTPStatus.FORBIDDEN
    code = "forbidden"
    default_message = "You do not have permission to perform this operation."


class ServiceUnavailableError(AppError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "service_unavailable"
    default_message = "A required service is temporarily unavailable."


_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def error_payload(
    *, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": get_request_id()}
    if details:
        body["details"] = details
    return {"error": body}


def error_response(
    status_code: int, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code=code, message=message, details=details),
    )


def _sanitize_validation_errors(errors: Sequence[Any]) -> list[dict[str, Any]]:
    # Never echo the rejected input back: it may contain personal data or secrets.
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        if not isinstance(err, dict):
            continue
        sanitized.append(
            {
                "loc": [str(part) for part in err.get("loc", ())],  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
                "message": str(err.get("msg", "Invalid value")),  # pyright: ignore[reportUnknownArgumentType]
                "type": str(err.get("type", "value_error")),  # pyright: ignore[reportUnknownArgumentType]
            }
        )
    return sanitized


async def _app_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - registered only for AppError
    if exc.status_code >= 500:
        logger.error("app_error", code=exc.code, error_message=exc.message)
    response = error_response(exc.status_code, exc.code, exc.message, exc.details)
    if isinstance(exc, AuthenticationError):
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _http_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = _STATUS_CODES.get(exc.status_code, "http_error")
    try:
        default_message = HTTPStatus(exc.status_code).phrase
    except ValueError:
        default_message = "HTTP error"
    # Only pass through framework-provided string details; never arbitrary objects.
    # FastAPI's HTTPException allows any JSON-able detail; Starlette types it as str.
    detail = cast(object, exc.detail)
    message = detail if isinstance(detail, str) else default_message
    response = error_response(exc.status_code, code, message)
    if exc.headers:
        for key, value in exc.headers.items():
            response.headers[key] = value
    return response


async def _validation_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    return error_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "validation_error",
        "The request parameters are invalid.",
        _sanitize_validation_errors(exc.errors()),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
