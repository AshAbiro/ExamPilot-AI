"""Offline test doubles for discovery: a fake web served through httpx.MockTransport.

No test in this package touches the network. Hostnames resolve through a fake
resolver to documentation/public addresses chosen per test.
"""

from __future__ import annotations

import gzip
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from data_pipeline.acquisition.url_policy import Resolver
from data_pipeline.discovery.config import (
    DiscoveryLimits,
    SourceDiscoveryConfig,
    SourceSpec,
)
from data_pipeline.discovery.engine import DiscoveryEngine
from data_pipeline.discovery.http import SafeFetcher
from data_pipeline.discovery.models import CrawlPolicyName

PUBLIC_IP = "93.184.216.34"
FIXED_NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

Handler = Callable[[httpx.Request], httpx.Response]


@dataclass
class FakeWeb:
    """Routes ``(method, url)`` or ``url`` to responses and records every request."""

    routes: dict[str, Handler | httpx.Response] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    default_robots: bool = True

    def add(self, url: str, response: httpx.Response | Handler) -> None:
        self.routes[url] = response

    def page(self, url: str, html: str, **headers: str) -> None:
        self.add(
            url,
            httpx.Response(
                200, headers={"content-type": "text/html; charset=utf-8", **headers}, text=html
            ),
        )

    def xml(self, url: str, body: str | bytes, content_type: str = "application/xml") -> None:
        data = body.encode() if isinstance(body, str) else body
        self.add(url, httpx.Response(200, headers={"content-type": content_type}, content=data))

    def json(self, url: str, payload: object) -> None:
        self.add(url, httpx.Response(200, json=payload))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        route = self.routes.get(f"{request.method} {url}") or self.routes.get(url)
        if route is None and url.endswith("/robots.txt") and self.default_robots:
            return httpx.Response(404)
        if route is None:
            return httpx.Response(404)
        response = route(request) if callable(route) else route
        return _fresh(response)

    def urls(self, method: str | None = None) -> list[str]:
        return [str(r.url) for r in self.requests if method is None or r.method == method]

    def client_factory(self, limits: DiscoveryLimits, _resolver: Resolver) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(self.handler),
            headers={"User-Agent": limits.user_agent},
            follow_redirects=False,
        )


def _fresh(response: httpx.Response) -> httpx.Response:
    """A new, unread response with the same raw bytes.

    ``httpx.Response(content=...)`` is read (and decoded) on construction, so it
    cannot be streamed with ``iter_raw``; the real transport never does that.
    """
    raw = b"".join(response.stream)  # type: ignore[arg-type]
    return httpx.Response(
        response.status_code, headers=response.headers, stream=httpx.ByteStream(raw)
    )


def public_resolver(_host: str) -> list[str]:
    return [PUBLIC_IP]


class FakeClock:
    """Monotonic clock advanced only by the fake sleep."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def fast_limits(**overrides: object) -> DiscoveryLimits:
    values: dict[str, object] = {
        "min_seconds_between_requests_per_host": 1.0,
        "backoff_base_seconds": 0.5,
        "backoff_max_seconds": 2.0,
    }
    values.update(overrides)
    return DiscoveryLimits(**values)  # type: ignore[arg-type]


def make_fetcher(
    web: FakeWeb,
    clock: FakeClock | None = None,
    *,
    resolver: Resolver = public_resolver,
    **limit_overrides: object,
) -> SafeFetcher:
    clock = clock or FakeClock()
    limits = fast_limits(**limit_overrides)
    return SafeFetcher(
        client=web.client_factory(limits, resolver),
        limits=limits,
        resolver=resolver,
        sleep=clock.sleep,
        clock=clock.clock,
    )


def make_engine(
    web: FakeWeb, clock: FakeClock | None = None, **limit_overrides: object
) -> DiscoveryEngine:
    clock = clock or FakeClock()
    return DiscoveryEngine(
        limits=fast_limits(**limit_overrides),
        client_factory=web.client_factory,
        resolver=public_resolver,
        sleep=clock.sleep,
        clock=clock.clock,
        now=lambda: FIXED_NOW,
    )


def make_spec(
    methods: list[dict[str, object]],
    *,
    policy: CrawlPolicyName = "bounded_links",
    domains: tuple[str, ...] = ("example.org",),
    category: str = "other",
    exam_codes: tuple[str, ...] = (),
) -> SourceSpec:
    return SourceSpec(
        slug="test-source",
        crawl_policy=policy,
        approved_domains=domains,
        config=SourceDiscoveryConfig.model_validate({"methods": methods}),
        category=category,
        exam_codes=exam_codes,
    )


def gzipped(data: bytes) -> bytes:
    return gzip.compress(data)
