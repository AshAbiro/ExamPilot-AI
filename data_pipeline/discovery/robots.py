"""robots.txt evaluation for discovery (RFC 9309, conservative reading).

- 2xx: parse the rules (at most 512 KiB, as RFC 9309 requires parsing at least that much).
- 401/403: treated as "disallow everything" (stricter than the RFC allows).
- other 4xx: no robots.txt, crawling is not restricted by robots.
- 5xx, network errors, policy blocks: "disallow everything" (RFC 9309 2.3.1.4).
- Crawl-delay is honoured up to ``max_crawl_delay_seconds``; a longer delay
  makes the host unavailable for this run rather than ignoring the request.

A robots.txt allowance is *not* permission to reproduce, redistribute or train
on content. It only governs whether our bot may request a URL at all.
"""

from __future__ import annotations

import urllib.robotparser
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from data_pipeline.discovery.http import (
    BudgetExhaustedError,
    CancelledError,
    FetchError,
    SafeFetcher,
)

RobotsState = Literal["allowed", "disallowed", "unavailable", "crawl_delay_too_long"]
_MAX_ROBOTS_BYTES = 512 * 1024


@dataclass(slots=True)
class _OriginRules:
    state: RobotsState
    parser: urllib.robotparser.RobotFileParser | None
    detail: str | None = None


class RobotsPolicy:
    """Per-run robots.txt cache. Call :meth:`allows` before every page request."""

    def __init__(self, fetcher: SafeFetcher, domains: Collection[str]) -> None:
        self._fetcher = fetcher
        self._domains = domains
        self._origins: dict[str, _OriginRules] = {}
        self.denied_urls = 0

    @property
    def states(self) -> dict[str, str]:
        return {origin: rules.state for origin, rules in self._origins.items()}

    def _load(self, origin: str) -> _OriginRules:
        robots_url = origin + "/robots.txt"
        try:
            result = self._fetcher.fetch(
                robots_url, domains=self._domains, kind="robots", max_bytes=_MAX_ROBOTS_BYTES
            )
        except (BudgetExhaustedError, CancelledError):
            raise  # run-level stops are not a robots.txt answer
        except FetchError as exc:
            status = exc.http_status
            if status in (401, 403):
                return _OriginRules("disallowed", None, f"robots.txt returned HTTP {status}")
            if status is not None and 400 <= status < 500:
                return _OriginRules("allowed", None, f"no robots.txt (HTTP {status})")
            return _OriginRules("unavailable", None, f"robots.txt unavailable ({exc.code})")
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(result.text().splitlines())
        agent = self._fetcher.limits.user_agent
        delay = parser.crawl_delay(agent)
        rate = parser.request_rate(agent)
        seconds = float(delay) if delay is not None else 0.0
        if rate is not None and rate.requests > 0:
            seconds = max(seconds, rate.seconds / rate.requests)
        if seconds > self._fetcher.limits.max_crawl_delay_seconds:
            return _OriginRules(
                "crawl_delay_too_long", parser, f"crawl delay {seconds:.0f}s exceeds the limit"
            )
        if seconds and self._fetcher.rate_limiter is not None:
            host = urlsplit(origin).hostname or ""
            self._fetcher.rate_limiter.set_interval(host, seconds)
        return _OriginRules("allowed", parser)

    def check(self, url: str) -> tuple[bool, str | None]:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = self._origins.get(origin)
        if rules is None:
            rules = self._load(origin)
            self._origins[origin] = rules
        if rules.state in ("disallowed", "unavailable", "crawl_delay_too_long"):
            return False, rules.detail or rules.state
        if rules.parser is None:
            return True, None
        if rules.parser.can_fetch(self._fetcher.limits.user_agent, url):
            return True, None
        self.denied_urls += 1
        return False, "disallowed by robots.txt"

    def summary(
        self,
    ) -> Literal["unknown", "allowed", "partially_allowed", "disallowed", "unavailable"]:
        """Overall state for the source (stored as ``sources.robots_status``)."""
        states = {rules.state for rules in self._origins.values()}
        if not states:
            return "unknown"
        if states == {"allowed"}:
            return "partially_allowed" if self.denied_urls else "allowed"
        if "allowed" in states:
            return "partially_allowed"
        if states <= {"unavailable"}:
            return "unavailable"
        return "disallowed"
