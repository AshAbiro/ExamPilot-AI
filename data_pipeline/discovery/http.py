"""The only network path used by discovery.

Every request is:
- limited to HTTPS on port 443 and to the source's approved domains,
  checked again on every redirect hop;
- DNS-pinned: the connection goes to an address that was resolved and
  checked as public *at connect time*, so a DNS answer cannot change between
  validation and connection (DNS rebinding);
- bounded: connect/read timeouts, a byte limit applied to *decoded* data
  (compressed responses are inflated incrementally with a hard cap), a
  request budget per run and a redirect limit;
- polite: robots.txt (for web pages), a minimum interval per host,
  Retry-After, exponential backoff and a small retry limit;
- anonymous: no cookies, no credentials, no proxy settings from the
  environment, and an identifying User-Agent.
"""

from __future__ import annotations

import time
import zlib
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from data_pipeline.acquisition.url_policy import (
    Resolver,
    UrlPolicyError,
    default_resolver,
    is_public_ip,
    validate_outbound_url,
)
from data_pipeline.discovery.config import DiscoveryLimits
from data_pipeline.discovery.models import DiscoveryEvent, Outcome

FetchKind = Literal["page", "sitemap", "feed", "api", "robots", "head"]

_CONTENT_TYPES: dict[FetchKind, tuple[str, ...]] = {
    "page": ("text/html", "application/xhtml+xml"),
    "sitemap": (
        "application/xml",
        "text/xml",
        "application/gzip",
        "application/x-gzip",
        "application/octet-stream",
        "text/plain",
    ),
    "feed": (
        "application/rss+xml",
        "application/atom+xml",
        "application/xml",
        "text/xml",
        "application/rdf+xml",
    ),
    "api": ("application/json",),
    "robots": (),  # any: robots.txt is parsed as text
    "head": (),
}
_ACCEPT: dict[FetchKind, str] = {
    "page": "text/html,application/xhtml+xml;q=0.9",
    "sitemap": "application/xml,text/xml;q=0.9,*/*;q=0.1",
    "feed": "application/rss+xml,application/atom+xml,application/xml;q=0.9,text/xml;q=0.8",
    "api": "application/json",
    "robots": "text/plain",
    "head": "*/*",
}
_RETRY_STATUSES = frozenset({429, 502, 503, 504})
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_KEPT_HEADERS = ("content-type", "etag", "last-modified", "retry-after", "x-ratelimit-remaining")


class FetchError(Exception):
    """A request failed or was refused by policy. ``code`` is stable for audit logs."""

    def __init__(
        self, code: str, message: str, *, url: str | None = None, http_status: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.url = url
        self.http_status = http_status


class BudgetExhaustedError(FetchError):
    def __init__(self) -> None:
        super().__init__("request_budget_exhausted", "per-run request budget exhausted")


class CancelledError(FetchError):
    def __init__(self) -> None:
        super().__init__("cancelled", "discovery run was cancelled")


# ---------------------------------------------------------------------------
# Transport: DNS pinning at connect time
# ---------------------------------------------------------------------------
class PinnedDnsBackend(httpcore.SyncBackend):
    """Resolve, check every address is public, then connect to a checked address.

    TLS still verifies the certificate against the *hostname*, because
    httpcore passes the request host as SNI/server_hostname to ``start_tls``.
    """

    def __init__(
        self,
        resolver: Resolver = default_resolver,
        is_allowed: Callable[[str], bool] = is_public_ip,
    ) -> None:
        self._resolver = resolver
        self._is_allowed = is_allowed

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        try:
            addresses = self._resolver(host)
        except OSError as exc:
            raise httpcore.ConnectError(f"could not resolve {host!r}") from exc
        if not addresses:
            raise httpcore.ConnectError(f"{host!r} resolved to no addresses")
        if not all(self._is_allowed(address) for address in addresses):
            raise httpcore.ConnectError(f"{host!r} resolves to a non-public address")
        last_error: Exception | None = None
        for address in addresses:
            try:
                return super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:  # try the next checked address
                last_error = exc
        raise httpcore.ConnectError(f"could not connect to {host!r}") from last_error


class PinnedTransport(httpx.HTTPTransport):
    """httpx transport whose connection pool uses :class:`PinnedDnsBackend`."""

    def __init__(self, backend: PinnedDnsBackend) -> None:
        super().__init__(trust_env=False)
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            max_connections=4,
            max_keepalive_connections=2,
            keepalive_expiry=5.0,
            http1=True,
            http2=False,
            network_backend=backend,
        )


def build_discovery_client(
    limits: DiscoveryLimits, resolver: Resolver = default_resolver
) -> httpx.Client:
    return httpx.Client(
        transport=PinnedTransport(PinnedDnsBackend(resolver)),
        follow_redirects=False,  # every hop is validated by SafeFetcher
        timeout=httpx.Timeout(limits.read_timeout_seconds, connect=limits.connect_timeout_seconds),
        headers={"User-Agent": limits.user_agent},
        trust_env=False,
    )


# ---------------------------------------------------------------------------
# Decompression with a hard output cap
# ---------------------------------------------------------------------------
class _BoundedInflater:
    def __init__(self, encoding: str, max_bytes: int) -> None:
        wbits = 16 + zlib.MAX_WBITS if encoding in ("gzip", "x-gzip") else zlib.MAX_WBITS
        self._inflater = zlib.decompressobj(wbits)
        self._fallback_raw = encoding == "deflate"
        self._max = max_bytes
        self._produced = 0

    def feed(self, chunk: bytes) -> bytes:
        output = bytearray()
        data = chunk
        while data:
            room = self._max - self._produced - len(output) + 1
            try:
                piece = self._inflater.decompress(data, room)
            except zlib.error:
                if self._fallback_raw and self._produced == 0 and not output:
                    # Some servers send raw deflate without the zlib header.
                    self._inflater = zlib.decompressobj(-zlib.MAX_WBITS)
                    self._fallback_raw = False
                    continue
                raise
            output += piece
            if self._produced + len(output) > self._max:
                raise FetchError("response_too_large", "decoded response exceeds the size limit")
            data = self._inflater.unconsumed_tail
        self._produced += len(output)
        return bytes(output)


def bounded_gunzip(data: bytes, max_bytes: int) -> bytes:
    """Inflate a gzip file (e.g. ``sitemap.xml.gz``) with a hard output cap."""
    inflater = _BoundedInflater("gzip", max_bytes)
    return inflater.feed(data)


# ---------------------------------------------------------------------------
# Politeness
# ---------------------------------------------------------------------------
class HostRateLimiter:
    """Minimum interval between requests to the same host (per run)."""

    def __init__(
        self,
        min_interval: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._default = min_interval
        self._intervals: dict[str, float] = {}
        self._next_allowed: dict[str, float] = {}
        self._clock = clock
        self._sleep = sleep

    def set_interval(self, host: str, seconds: float) -> None:
        self._intervals[host] = max(self._default, seconds)

    def interval(self, host: str) -> float:
        return self._intervals.get(host, self._default)

    def wait(self, host: str) -> float:
        now = self._clock()
        ready_at = self._next_allowed.get(host, now)
        delay = max(0.0, ready_at - now)
        if delay:
            self._sleep(delay)
        self._next_allowed[host] = max(now, ready_at) + self.interval(host)
        return delay

    def defer(self, host: str, seconds: float) -> None:
        """Push the next allowed request time back (Retry-After, backoff)."""
        now = self._clock()
        self._next_allowed[host] = max(self._next_allowed.get(host, now), now + seconds)


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


# ---------------------------------------------------------------------------
# Fetcher
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FetchResult:
    requested_url: str
    final_url: str
    status: int
    headers: dict[str, str]
    body: bytes
    not_modified: bool = False
    redirects: tuple[str, ...] = ()

    @property
    def content_type(self) -> str | None:
        value = self.headers.get("content-type")
        return value.split(";", 1)[0].strip().lower() if value else None

    @property
    def charset(self) -> str:
        value = self.headers.get("content-type", "")
        for part in value.split(";")[1:]:
            key, _, val = part.partition("=")
            if key.strip().lower() == "charset" and val.strip():
                return val.strip().strip('"')
        return "utf-8"

    def text(self) -> str:
        try:
            return self.body.decode(self.charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


RobotsCheck = Callable[[str], tuple[bool, str | None]]


@dataclass(slots=True)
class SafeFetcher:
    """Bounded, allowlisted fetcher for one discovery run."""

    client: httpx.Client
    limits: DiscoveryLimits
    resolver: Resolver = default_resolver
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    is_cancelled: Callable[[], bool] = lambda: False
    events: list[DiscoveryEvent] = field(default_factory=list[DiscoveryEvent])
    requests_made: int = 0
    rate_limiter: HostRateLimiter | None = None
    robots_check: RobotsCheck | None = None

    def __post_init__(self) -> None:
        if self.rate_limiter is None:
            self.rate_limiter = HostRateLimiter(
                self.limits.min_seconds_between_requests_per_host,
                clock=self.clock,
                sleep=self.sleep,
            )

    # -- audit -------------------------------------------------------------
    def record(
        self,
        action: str,
        outcome: Outcome,
        url: str | None = None,
        *,
        http_status: int | None = None,
        error_code: str | None = None,
        detail: str | None = None,
    ) -> None:
        self.events.append(
            DiscoveryEvent(
                action=action,
                outcome=outcome,
                url=url,
                http_status=http_status,
                error_code=error_code,
                detail=detail[:500] if detail else None,
                at=datetime.now(UTC),
            )
        )

    def _record_failure(self, exc: FetchError, current: str) -> None:
        self.record(
            "fetch",
            "blocked" if exc.code.startswith("blocked_") else "failed",
            exc.url or current,
            http_status=exc.http_status,
            error_code=exc.code,
            detail=str(exc),
        )

    # -- checks ------------------------------------------------------------
    def _validate(self, url: str, domains: Collection[str]) -> None:
        try:
            validate_outbound_url(url, approved_domains=domains, resolver=self.resolver)
        except UrlPolicyError as exc:
            raise FetchError(f"blocked_{exc.code}", str(exc), url=url) from exc

    def _check_robots(self, url: str, kind: FetchKind) -> None:
        if kind in ("robots", "api") or self.robots_check is None:
            return
        allowed, reason = self.robots_check(url)
        if not allowed:
            raise FetchError("blocked_robots_txt", reason or "disallowed by robots.txt", url=url)

    def _take_budget(self) -> None:
        if self.is_cancelled():
            raise CancelledError
        if self.requests_made >= self.limits.max_requests_per_run:
            raise BudgetExhaustedError
        self.requests_made += 1

    # -- body --------------------------------------------------------------
    def _read_body(self, response: httpx.Response, max_bytes: int) -> bytes:
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        declared = response.headers.get("content-length")
        if encoding == "identity" and declared and declared.isdigit() and int(declared) > max_bytes:
            raise FetchError("response_too_large", "declared length exceeds the size limit")
        inflater: _BoundedInflater | None = None
        if encoding in ("gzip", "x-gzip", "deflate"):
            inflater = _BoundedInflater(encoding, max_bytes)
        elif encoding not in ("identity", ""):
            raise FetchError("unsupported_content_encoding", f"content encoding {encoding!r}")
        body = bytearray()
        raw_total = 0
        raw: Iterator[bytes] = response.iter_raw(chunk_size=16384)
        for chunk in raw:
            raw_total += len(chunk)
            if raw_total > max_bytes:
                raise FetchError("response_too_large", "response exceeds the size limit")
            body += inflater.feed(chunk) if inflater else chunk
            if len(body) > max_bytes:
                raise FetchError("response_too_large", "response exceeds the size limit")
        return bytes(body)

    # -- response handling ---------------------------------------------------
    @staticmethod
    def _request_headers(
        kind: FetchKind, conditional: tuple[str | None, str | None] | None
    ) -> dict[str, str]:
        headers = {"Accept": _ACCEPT[kind], "Accept-Encoding": "gzip, deflate"}
        if conditional:
            etag, last_modified = conditional
            if etag:
                headers["If-None-Match"] = etag
            if last_modified:
                headers["If-Modified-Since"] = last_modified
        return headers

    def _redirect_target(
        self,
        response: httpx.Response,
        current: str,
        redirects: list[str],
        domains: Collection[str],
        kind: FetchKind,
    ) -> str:
        location = response.headers.get("location")
        if not location:
            raise FetchError("redirect_without_location", "redirect without Location", url=current)
        target = urljoin(current, location)
        if len(redirects) >= self.limits.max_redirects:
            raise FetchError("too_many_redirects", "redirect limit reached", url=target)
        self.record(
            "redirect", "succeeded", current, http_status=response.status_code, detail=target
        )
        self._validate(target, domains)
        self._check_robots(target, kind)
        return target

    def _retry_wait(self, response: httpx.Response, current: str, attempt: int) -> float:
        status = response.status_code
        delay = parse_retry_after(response.headers.get("retry-after"))
        if delay is not None and delay > self.limits.max_retry_after_seconds:
            raise FetchError(
                "retry_after_too_long",
                f"server asked to wait {delay:.0f}s",
                url=current,
                http_status=status,
            )
        wait = delay if delay is not None else self.limits.backoff(attempt)
        self.record(
            "fetch",
            "failed",
            current,
            http_status=status,
            error_code="retrying",
            detail=f"retry in {wait:.1f}s",
        )
        return wait

    @staticmethod
    def _check_final_response(
        status: int, kept: dict[str, str], current: str, kind: FetchKind
    ) -> None:
        if status == 429 or (status == 403 and kept.get("x-ratelimit-remaining") == "0"):
            # GitHub signals an exhausted quota with 403 plus this header.
            raise FetchError(
                "rate_limited",
                f"HTTP {status}: rate limit reached",
                url=current,
                http_status=status,
            )
        if status >= 400:
            raise FetchError("http_error", f"HTTP {status}", url=current, http_status=status)
        expected = _CONTENT_TYPES[kind]
        content_type = (kept.get("content-type") or "").split(";", 1)[0].strip().lower()
        if expected and content_type and content_type not in expected:
            raise FetchError(
                "unexpected_content_type",
                f"expected {kind}, got {content_type!r}",
                url=current,
                http_status=status,
            )

    def _transport_failure(
        self, exc: Exception, current: str, attempt: int
    ) -> tuple[FetchError, bool]:
        code = "timeout" if isinstance(exc, httpx.TimeoutException) else "network_error"
        if isinstance(exc, httpx.ConnectError) and "non-public" in str(exc):
            code = "blocked_non_public_address"
        retryable = code in ("timeout", "network_error") and attempt < self.limits.max_attempts
        self.record(
            "fetch",
            "blocked" if code.startswith("blocked") else "failed",
            current,
            error_code="retrying" if retryable else code,
            detail=type(exc).__name__,
        )
        return FetchError(code, type(exc).__name__, url=current), retryable

    # -- main entry point ----------------------------------------------------
    def fetch(
        self,
        url: str,
        *,
        domains: Collection[str],
        kind: FetchKind,
        conditional: tuple[str | None, str | None] | None = None,
        max_bytes: int | None = None,
    ) -> FetchResult:
        """GET ``url`` (HEAD for ``kind="head"``) under every safety rule.

        Raises :class:`FetchError` (and subclasses) on any refusal or failure.
        """
        limit = max_bytes or self.limits.max_response_bytes
        current = url
        redirects: list[str] = []
        try:
            self._validate(current, domains)
            self._check_robots(current, kind)
        except FetchError as exc:
            self._record_failure(exc, current)
            raise
        headers = self._request_headers(kind, conditional)
        method = "HEAD" if kind == "head" else "GET"
        rate_limiter = self.rate_limiter
        assert rate_limiter is not None  # noqa: S101 - set in __post_init__
        attempt = 0
        while True:
            self._take_budget()
            host = urlsplit(current).hostname or ""
            rate_limiter.wait(host)
            attempt += 1
            try:
                with self.client.stream(method, current, headers=headers) as response:
                    status = response.status_code
                    kept = {
                        name: response.headers[name]
                        for name in _KEPT_HEADERS
                        if name in response.headers
                    }
                    if status in _REDIRECT_STATUSES:
                        target = self._redirect_target(response, current, redirects, domains, kind)
                        redirects.append(current)
                        current, attempt = target, 0
                        continue
                    if status == 304:
                        self.record("fetch", "not_modified", current, http_status=status)
                        return FetchResult(
                            url,
                            current,
                            status,
                            kept,
                            b"",
                            not_modified=True,
                            redirects=tuple(redirects),
                        )
                    if status in _RETRY_STATUSES and attempt < self.limits.max_attempts:
                        rate_limiter.defer(host, self._retry_wait(response, current, attempt))
                        continue
                    self._check_final_response(status, kept, current, kind)
                    body = b"" if method == "HEAD" else self._read_body(response, limit)
            except FetchError as exc:
                self._record_failure(exc, current)
                raise
            except (httpx.TransportError, zlib.error) as exc:
                error, retryable = self._transport_failure(exc, current, attempt)
                if retryable:
                    rate_limiter.defer(host, self.limits.backoff(attempt))
                    continue
                raise error from exc
            self.record("fetch", "succeeded", current, http_status=status)
            return FetchResult(url, current, status, kept, body, redirects=tuple(redirects))
