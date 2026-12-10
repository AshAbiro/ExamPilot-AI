"""Provider-neutral error model. Every adapter maps its SDK errors onto these codes."""

from __future__ import annotations

from enum import StrEnum


class AIErrorCode(StrEnum):
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    UNAVAILABLE = "unavailable"
    QUOTA_EXCEEDED = "quota_exceeded"
    AUTHENTICATION = "authentication"
    PERMISSION_DENIED = "permission_denied"
    INVALID_REQUEST = "invalid_request"
    CONTENT_FILTERED = "content_filtered"
    INVALID_RESPONSE = "invalid_response"
    CAPABILITY_NOT_SUPPORTED = "capability_not_supported"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    UNKNOWN = "unknown"


RETRYABLE_CODES = frozenset(
    {AIErrorCode.TIMEOUT, AIErrorCode.RATE_LIMITED, AIErrorCode.UNAVAILABLE}
)


class AIProviderError(Exception):
    def __init__(
        self,
        code: AIErrorCode,
        message: str,
        *,
        provider: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.provider = provider
        self.retry_after_seconds = retry_after_seconds

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE_CODES

    def __repr__(self) -> str:
        return f"AIProviderError(code={self.code.value!r}, provider={self.provider!r})"


def code_for_http_status(status: int) -> AIErrorCode:
    """Map an upstream HTTP status to a normalised code (for HTTP-based adapters)."""
    if status in (401,):
        return AIErrorCode.AUTHENTICATION
    if status == 403:
        return AIErrorCode.PERMISSION_DENIED
    if status in (400, 404, 409, 413, 422):
        return AIErrorCode.INVALID_REQUEST
    if status == 408:
        return AIErrorCode.TIMEOUT
    if status == 429:
        return AIErrorCode.RATE_LIMITED
    if status in (500, 502, 503, 504, 529):
        return AIErrorCode.UNAVAILABLE
    return AIErrorCode.UNKNOWN
