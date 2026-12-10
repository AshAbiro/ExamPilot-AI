"""Pure-ASGI middleware: request identifiers, access logging, last-resort error
handling and security headers.

Pure ASGI (rather than ``BaseHTTPMiddleware``) keeps streaming and contextvars
behaviour correct and avoids an extra task per request.
"""

from __future__ import annotations

import json
import time
from typing import Final

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_payload
from app.core.logging import get_logger
from app.core.request_context import (
    REQUEST_ID_HEADER,
    accept_or_generate,
    reset_request_id,
    set_request_id,
)

logger = get_logger("app.access")

_DOCS_PATHS: Final = ("/docs", "/redoc", "/openapi.json")
_API_CSP: Final = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"


class RequestContextMiddleware:
    """Assigns a request ID, logs one structured access line, and converts any
    unhandled exception into a sanitised 500 response that carries the request ID."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = accept_or_generate(Headers(scope=scope).get(REQUEST_ID_HEADER))
        scope.setdefault("state", {})["request_id"] = request_id
        token = set_request_id(request_id)
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("unhandled_exception", path=scope.get("path"))
            if response_started:
                raise
            status_code = 500
            body = json.dumps(
                error_payload(code="internal_error", message="An unexpected error occurred.")
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (REQUEST_ID_HEADER.lower().encode("ascii"), request_id.encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            logger.info(
                "http_request",
                method=scope.get("method"),
                path=scope.get("path"),  # query strings are deliberately not logged
                status=status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            structlog.contextvars.unbind_contextvars("request_id")
            reset_request_id(token)


class SecurityHeadersMiddleware:
    """Adds conservative security headers. HSTS is only sent in production, where
    TLS is terminated in front of the API."""

    def __init__(self, app: ASGIApp, *, enable_hsts: bool = False) -> None:
        self.app = app
        self.enable_hsts = enable_hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        is_docs = path.startswith(_DOCS_PATHS)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
                headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                if not is_docs:
                    # Swagger UI needs scripts/styles; every other route serves JSON only.
                    headers.setdefault("Content-Security-Policy", _API_CSP)
                if self.enable_hsts:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
                    )
            await send(message)

        await self.app(scope, receive, send_wrapper)
