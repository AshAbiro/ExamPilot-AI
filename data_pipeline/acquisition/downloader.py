"""Safe, rights-aware resource downloader (Phase 1.3).

Enforces:
* Approved-domain + public-IP URL validation on initial URL and every redirect hop.
* DNS pinning via :class:`PinnedTransport` / :class:`PinnedDnsBackend`.
* robots.txt compliance (non-API downloads) and per-host politeness delay.
* Conditional GET (ETag / Last-Modified) for incremental updates.
* Bounded streaming & decompression (protects against huge payloads & zip bombs).
* Content-sniffing + declared Content-Type verification via :func:`validate_acquired_bytes`.
"""

from __future__ import annotations

import time
import zlib
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx

from data_pipeline.acquisition.policy import AcquisitionPolicy
from data_pipeline.acquisition.url_policy import (
    Resolver,
    UrlPolicyError,
    default_resolver,
    validate_outbound_url,
)
from data_pipeline.deduplication.checksums import sha256_bytes
from data_pipeline.discovery.http import (
    BoundedInflater,
    HostRateLimiter,
    PinnedDnsBackend,
    PinnedTransport,
    RobotsCheck,
    parse_retry_after,
)
from data_pipeline.validators.file_types import FileKind, validate_acquired_bytes

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_KEPT_HEADERS = ("content-type", "etag", "last-modified", "retry-after", "x-ratelimit-remaining")


@dataclass(frozen=True, slots=True)
class AcquisitionRequest:
    resource_id: str
    url: str
    approved_domains: tuple[str, ...]
    allowed_file_kinds: frozenset[FileKind] | None = None
    etag: str | None = None
    last_modified: str | None = None
    max_bytes: int | None = None
    bypass_robots: bool = False


@dataclass(frozen=True, slots=True)
class AcquisitionDownloadResult:
    outcome: str
    requested_url: str
    final_url: str
    http_status: int | None = None
    content_type: str | None = None
    file_kind: FileKind | None = None
    byte_size: int | None = None
    content_checksum: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    robots_allowed: bool | None = None
    error_code: str | None = None
    error_message: str | None = None
    raw_bytes: bytes | None = None
    quarantine_reason: str | None = None


def build_acquisition_client(
    policy: AcquisitionPolicy, resolver: Resolver = default_resolver
) -> httpx.Client:
    return httpx.Client(
        transport=PinnedTransport(PinnedDnsBackend(resolver)),
        follow_redirects=False,
        timeout=httpx.Timeout(policy.read_timeout_seconds, connect=policy.connect_timeout_seconds),
        headers={"User-Agent": policy.user_agent},
        trust_env=False,
    )


def _conditional_headers(request: AcquisitionRequest) -> dict[str, str]:
    headers: dict[str, str] = {"Accept-Encoding": "gzip, deflate"}
    if request.etag:
        headers["If-None-Match"] = request.etag
    if request.last_modified:
        headers["If-Modified-Since"] = request.last_modified
    return headers


@dataclass(slots=True)
class SafeAcquisitionFetcher:
    client: httpx.Client
    policy: AcquisitionPolicy = field(default_factory=AcquisitionPolicy)
    resolver: Resolver = default_resolver
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    is_cancelled: Callable[[], bool] = lambda: False
    robots_check: RobotsCheck | None = None
    rate_limiter: HostRateLimiter | None = None

    def __post_init__(self) -> None:
        if self.rate_limiter is None:
            self.rate_limiter = HostRateLimiter(
                self.policy.min_seconds_between_requests_per_host,
                clock=self.clock,
                sleep=self.sleep,
            )

    def _validate_url(self, url: str, domains: Collection[str]) -> str | None:
        try:
            validate_outbound_url(url, approved_domains=domains, resolver=self.resolver)
        except UrlPolicyError as exc:
            return exc.code
        return None

    def _preflight(
        self, request: AcquisitionRequest
    ) -> tuple[AcquisitionDownloadResult | None, bool | None]:
        if self.is_cancelled():
            return (
                AcquisitionDownloadResult(
                    outcome="cancelled",
                    requested_url=request.url,
                    final_url=request.url,
                    error_code="cancelled",
                    error_message="acquisition cancelled before start",
                ),
                None,
            )
        policy_err = self._validate_url(request.url, request.approved_domains)
        if policy_err is not None:
            return (
                AcquisitionDownloadResult(
                    outcome="blocked",
                    requested_url=request.url,
                    final_url=request.url,
                    error_code=f"blocked_{policy_err}",
                    error_message=f"URL rejected by policy: {policy_err}",
                ),
                None,
            )
        if not request.bypass_robots and self.robots_check is not None:
            allowed, reason = self.robots_check(request.url)
            if not allowed:
                return (
                    AcquisitionDownloadResult(
                        outcome="blocked",
                        requested_url=request.url,
                        final_url=request.url,
                        robots_allowed=False,
                        error_code="blocked_robots_txt",
                        error_message=reason or "disallowed by robots.txt",
                    ),
                    False,
                )
            return None, True
        return None, None

    def _read_body(
        self, response: httpx.Response, max_bytes: int
    ) -> tuple[bytes | None, str | None, str | None]:
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        declared = response.headers.get("content-length")
        if encoding == "identity" and declared and declared.isdigit() and int(declared) > max_bytes:
            return None, "response_too_large", "declared length exceeds the size limit"
        inflater: BoundedInflater | None = None
        if encoding in ("gzip", "x-gzip", "deflate"):
            inflater = BoundedInflater(encoding, max_bytes)
        elif encoding not in ("identity", ""):
            return None, "unsupported_content_encoding", f"content encoding {encoding!r}"

        body = bytearray()
        raw_total = 0
        raw: Iterator[bytes] = response.iter_raw(chunk_size=16384)
        for chunk in raw:
            if self.is_cancelled():
                return None, "cancelled", "acquisition cancelled during download"
            raw_total += len(chunk)
            if raw_total > max_bytes:
                return None, "response_too_large", "response exceeds the size limit"
            try:
                piece = inflater.feed(chunk) if inflater else chunk
            except Exception as exc:  # noqa: BLE001
                return None, "response_too_large", str(exc)
            body += piece
            if len(body) > max_bytes:
                return None, "response_too_large", "decoded response exceeds the size limit"
        return bytes(body), None, None

    def _handle_redirect(
        self,
        request: AcquisitionRequest,
        response: httpx.Response,
        current: str,
        redirects: list[str],
        robots_allowed: bool | None,
    ) -> tuple[str | None, AcquisitionDownloadResult | None, bool | None]:
        status = response.status_code
        location = response.headers.get("location")
        if not location:
            return (
                None,
                AcquisitionDownloadResult(
                    outcome="failed",
                    requested_url=request.url,
                    final_url=current,
                    http_status=status,
                    robots_allowed=robots_allowed,
                    error_code="redirect_without_location",
                    error_message="redirect without Location header",
                ),
                robots_allowed,
            )
        target = urljoin(current, location)
        if len(redirects) >= self.policy.max_redirects:
            return (
                None,
                AcquisitionDownloadResult(
                    outcome="failed",
                    requested_url=request.url,
                    final_url=target,
                    http_status=status,
                    robots_allowed=robots_allowed,
                    error_code="too_many_redirects",
                    error_message="redirect limit reached",
                ),
                robots_allowed,
            )
        hop_err = self._validate_url(target, request.approved_domains)
        if hop_err is not None:
            return (
                None,
                AcquisitionDownloadResult(
                    outcome="blocked",
                    requested_url=request.url,
                    final_url=target,
                    http_status=status,
                    robots_allowed=robots_allowed,
                    error_code=f"blocked_{hop_err}",
                    error_message=f"redirect rejected by policy: {hop_err}",
                ),
                robots_allowed,
            )
        if not request.bypass_robots and self.robots_check is not None:
            hop_ok, hop_reason = self.robots_check(target)
            robots_allowed = hop_ok
            if not hop_ok:
                return (
                    None,
                    AcquisitionDownloadResult(
                        outcome="blocked",
                        requested_url=request.url,
                        final_url=target,
                        http_status=status,
                        robots_allowed=False,
                        error_code="blocked_robots_txt",
                        error_message=hop_reason or "redirect disallowed by robots.txt",
                    ),
                    False,
                )
        return target, None, robots_allowed

    @staticmethod
    def _error_for_status(
        request: AcquisitionRequest,
        current: str,
        status: int,
        kept: dict[str, str],
        robots_allowed: bool | None,
    ) -> AcquisitionDownloadResult | None:
        if status == 429 or (status == 403 and kept.get("x-ratelimit-remaining") == "0"):
            return AcquisitionDownloadResult(
                outcome="failed",
                requested_url=request.url,
                final_url=current,
                http_status=status,
                robots_allowed=robots_allowed,
                error_code="rate_limited",
                error_message=f"HTTP {status}: rate limit reached",
            )
        if status >= 400:
            return AcquisitionDownloadResult(
                outcome="failed",
                requested_url=request.url,
                final_url=current,
                http_status=status,
                robots_allowed=robots_allowed,
                error_code="http_error",
                error_message=f"HTTP {status}",
            )
        return None

    def _finalize_bytes(
        self,
        request: AcquisitionRequest,
        *,
        current: str,
        status: int,
        kept: dict[str, str],
        raw_bytes: bytes,
        allowed_kinds: frozenset[FileKind],
        robots_allowed: bool | None,
    ) -> AcquisitionDownloadResult:
        content_type = kept.get("content-type")
        verdict = validate_acquired_bytes(
            raw_bytes,
            content_type,
            allowed_kinds,
            max_uncompressed_bytes=self.policy.max_uncompressed_bytes,
        )
        checksum = sha256_bytes(raw_bytes)
        if not verdict.accepted:
            return AcquisitionDownloadResult(
                outcome="quarantined",
                requested_url=request.url,
                final_url=current,
                http_status=status,
                content_type=content_type,
                file_kind=verdict.sniffed,
                byte_size=len(raw_bytes),
                content_checksum=checksum,
                etag=kept.get("etag"),
                last_modified=kept.get("last-modified"),
                robots_allowed=robots_allowed,
                error_code="quarantined_invalid_file",
                error_message=verdict.reason or "file failed content validation",
                raw_bytes=raw_bytes,
                quarantine_reason=verdict.reason or "file failed content validation",
            )
        return AcquisitionDownloadResult(
            outcome="succeeded",
            requested_url=request.url,
            final_url=current,
            http_status=status,
            content_type=content_type,
            file_kind=verdict.sniffed,
            byte_size=len(raw_bytes),
            content_checksum=checksum,
            etag=kept.get("etag"),
            last_modified=kept.get("last-modified"),
            robots_allowed=robots_allowed,
            raw_bytes=raw_bytes,
        )

    def download(self, request: AcquisitionRequest) -> AcquisitionDownloadResult:
        blocked, robots_allowed = self._preflight(request)
        if blocked is not None:
            return blocked

        headers = _conditional_headers(request)

        limit = min(request.max_bytes or self.policy.max_bytes, self.policy.max_bytes)
        allowed_kinds = request.allowed_file_kinds or self.policy.allowed_file_kinds
        current = request.url
        redirects: list[str] = []
        rate_limiter = self.rate_limiter
        assert rate_limiter is not None  # noqa: S101

        attempt = 0
        while True:
            if self.is_cancelled():
                return AcquisitionDownloadResult(
                    outcome="cancelled",
                    requested_url=request.url,
                    final_url=current,
                    robots_allowed=robots_allowed,
                    error_code="cancelled",
                    error_message="acquisition cancelled",
                )
            host = urlsplit(current).hostname or ""
            rate_limiter.wait(host)
            attempt += 1
            try:
                with self.client.stream("GET", current, headers=headers) as response:
                    status = response.status_code
                    kept = {
                        name: response.headers[name]
                        for name in _KEPT_HEADERS
                        if name in response.headers
                    }
                    if status in _REDIRECT_STATUSES:
                        target, err, robots_allowed = self._handle_redirect(
                            request, response, current, redirects, robots_allowed
                        )
                        if err is not None or target is None:
                            return err or self._failure(
                                request, current, robots_allowed, "redirect_invalid", "no target"
                            )
                        redirects.append(current)
                        current, attempt = target, 0
                        continue
                    if status == 304:
                        return AcquisitionDownloadResult(
                            outcome="not_modified",
                            requested_url=request.url,
                            final_url=current,
                            http_status=304,
                            etag=kept.get("etag") or request.etag,
                            last_modified=kept.get("last-modified") or request.last_modified,
                            robots_allowed=robots_allowed,
                        )
                    if (
                        status in self.policy.retry.retry_on_status
                        and attempt < self.policy.retry.max_attempts
                    ):
                        too_long = self._defer_retry(host, kept, attempt)
                        if too_long is not None:
                            return self._failure(
                                request,
                                current,
                                robots_allowed,
                                "retry_after_too_long",
                                too_long,
                                http_status=status,
                            )
                        continue
                    err_res = self._error_for_status(request, current, status, kept, robots_allowed)
                    if err_res is not None:
                        return err_res
                    raw_bytes, err_code, err_msg = self._read_body(response, limit)
                    if err_code is not None or raw_bytes is None:
                        return AcquisitionDownloadResult(
                            outcome="cancelled" if err_code == "cancelled" else "failed",
                            requested_url=request.url,
                            final_url=current,
                            http_status=status,
                            robots_allowed=robots_allowed,
                            error_code=err_code,
                            error_message=err_msg,
                        )
            except (httpx.TransportError, zlib.error) as exc:
                final = self._transport_failure(exc, request, current, robots_allowed, attempt)
                if final is not None:
                    return final
                rate_limiter.defer(host, self.policy.retry.delay_for(attempt))
                continue

            return self._finalize_bytes(
                request,
                current=current,
                status=status,
                kept=kept,
                raw_bytes=raw_bytes,
                allowed_kinds=allowed_kinds,
                robots_allowed=robots_allowed,
            )

    def _defer_retry(self, host: str, kept: dict[str, str], attempt: int) -> str | None:
        """Schedule a retry for a retryable status; return a reason if the wait is too long."""
        delay = parse_retry_after(kept.get("retry-after"), now=datetime.now(UTC))
        if delay is not None and delay > self.policy.max_retry_after_seconds:
            return f"server asked to wait {delay:.0f}s"
        rate_limiter = self.rate_limiter
        assert rate_limiter is not None  # noqa: S101
        rate_limiter.defer(
            host, delay if delay is not None else self.policy.retry.delay_for(attempt)
        )
        return None

    def _transport_failure(
        self,
        exc: Exception,
        request: AcquisitionRequest,
        current: str,
        robots_allowed: bool | None,
        attempt: int,
    ) -> AcquisitionDownloadResult | None:
        """Final result for a transport error, or None when it should be retried."""
        if isinstance(exc, httpx.ConnectError) and "non-public" in str(exc):
            return AcquisitionDownloadResult(
                outcome="blocked",
                requested_url=request.url,
                final_url=current,
                robots_allowed=robots_allowed,
                error_code="blocked_non_public_address",
                error_message=type(exc).__name__,
            )
        if attempt < self.policy.retry.max_attempts:
            return None
        code = "timeout" if isinstance(exc, httpx.TimeoutException) else "network_error"
        return self._failure(request, current, robots_allowed, code, type(exc).__name__)

    @staticmethod
    def _failure(
        request: AcquisitionRequest,
        current: str,
        robots_allowed: bool | None,
        code: str,
        message: str,
        *,
        http_status: int | None = None,
    ) -> AcquisitionDownloadResult:
        return AcquisitionDownloadResult(
            outcome="failed",
            requested_url=request.url,
            final_url=current,
            http_status=http_status,
            robots_allowed=robots_allowed,
            error_code=code,
            error_message=message,
        )
