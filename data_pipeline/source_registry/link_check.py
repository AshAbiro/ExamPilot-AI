"""Polite reachability checks for registry entries.

One request per source (HEAD, falling back to a small ranged GET), sequential,
with a delay between requests, robots.txt respected, no cookies, and every hop
validated against the SSRF policy. Nothing is downloaded or stored.
"""

from __future__ import annotations

import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx

from data_pipeline.acquisition.audit import AcquisitionAuditEvent, AuditSink, InMemoryAuditSink
from data_pipeline.acquisition.policy import AcquisitionPolicy
from data_pipeline.acquisition.url_policy import UrlPolicyError, validate_outbound_url

LinkStatus = str  # "reachable" | "redirected" | "unreachable" | "blocked_by_policy"


@dataclass(frozen=True, slots=True)
class LinkCheckResult:
    slug: str
    url: str
    status: LinkStatus
    http_status: int | None
    final_url: str | None
    detail: str | None
    checked_at: str


def _validate_any_public_host(url: str) -> object:
    return validate_outbound_url(url, approved_domains=None)


class LinkChecker:
    def __init__(
        self,
        client: httpx.Client,
        policy: AcquisitionPolicy | None = None,
        audit: AuditSink | None = None,
        validate: Callable[[str], object] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._policy = policy or AcquisitionPolicy()
        self._audit = audit or InMemoryAuditSink()
        self._validate = validate or _validate_any_public_host
        self._sleep = sleep
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                self._validate(origin + "/robots.txt")
                response = self._client.get(origin + "/robots.txt")
                if response.status_code in (401, 403):
                    # RFC 9309: an unauthorised robots.txt means "assume full disallow".
                    parser.parse(["User-agent: *", "Disallow: /"])
                elif response.status_code >= 400:
                    parser.parse([])  # no robots.txt: crawling not restricted
                else:
                    parser.parse(response.text.splitlines())
            except (httpx.HTTPError, UrlPolicyError):
                parser = None  # robots.txt unavailable: fall back to allowing one check
            self._robots[origin] = parser
        parser = self._robots[origin]
        return True if parser is None else parser.can_fetch(self._policy.user_agent, url)

    def _request(self, url: str) -> httpx.Response:
        response = self._client.head(url)
        if response.status_code in (403, 405, 501):
            # Some servers reject HEAD; ask for the first byte only.
            response = self._client.get(url, headers={"Range": "bytes=0-0"})
        return response

    def check(self, slug: str, url: str) -> LinkCheckResult:
        result = self._check(slug, url)
        outcome = {
            "reachable": "succeeded",
            "redirected": "succeeded",
            "blocked_by_policy": "blocked",
        }
        self._audit.record(
            AcquisitionAuditEvent(
                action="link_check",
                url=url,
                outcome=outcome.get(result.status, "failed"),
                http_status=result.http_status,
                final_url=result.final_url,
                detail=result.detail,
            )
        )
        return result

    def _check(self, slug: str, url: str) -> LinkCheckResult:
        def result(
            status: LinkStatus,
            *,
            http_status: int | None = None,
            final_url: str | None = None,
            detail: str | None = None,
        ) -> LinkCheckResult:
            return LinkCheckResult(
                slug, url, status, http_status, final_url, detail, datetime.now(UTC).isoformat()
            )

        current = url
        try:
            self._validate(current)
            if not self._robots_allows(current):
                return result("blocked_by_policy", detail="disallowed by robots.txt")
            for _hop in range(self._policy.max_redirects + 1):
                response = self._request(current)
                if response.is_redirect and "location" in response.headers:
                    current = urljoin(current, response.headers["location"])
                    self._validate(current)
                    continue
                if response.status_code < 400:
                    status = "redirected" if current != url else "reachable"
                    return result(status, http_status=response.status_code, final_url=current)
                return result(
                    "unreachable",
                    http_status=response.status_code,
                    final_url=current,
                    detail="HTTP error status",
                )
            return result("unreachable", final_url=current, detail="too many redirects")
        except UrlPolicyError as exc:
            return result("blocked_by_policy", final_url=current, detail=exc.code)
        except httpx.HTTPError as exc:
            return result("unreachable", final_url=current, detail=type(exc).__name__)

    def check_all(self, entries: list[tuple[str, str]]) -> list[LinkCheckResult]:
        results: list[LinkCheckResult] = []
        for index, (slug, url) in enumerate(entries):
            if index:
                self._sleep(self._policy.min_seconds_between_requests_per_host)
            results.append(self.check(slug, url))
        return results


def build_client(policy: AcquisitionPolicy) -> httpx.Client:
    return httpx.Client(
        follow_redirects=False,  # every hop is validated by LinkChecker
        timeout=httpx.Timeout(policy.read_timeout_seconds, connect=policy.connect_timeout_seconds),
        headers={"User-Agent": policy.user_agent},
        trust_env=False,
    )
