"""SafeFetcher, transport pinning, decompression limits, politeness and robots.txt."""

from __future__ import annotations

import gzip
import zlib

import httpcore
import httpx
import pytest

from data_pipeline.discovery.http import (
    BudgetExhaustedError,
    CancelledError,
    FetchError,
    FetchResult,
    HostRateLimiter,
    PinnedDnsBackend,
    SafeFetcher,
    bounded_gunzip,
    parse_retry_after,
)
from data_pipeline.discovery.robots import RobotsPolicy
from data_pipeline.tests.discovery_fakes import FakeClock, FakeWeb, make_fetcher

DOMAINS = ("example.org",)
PAGE = "https://example.org/page"


def _fetch(web: FakeWeb, url: str = PAGE) -> FetchResult:
    return make_fetcher(web).fetch(url, domains=DOMAINS, kind="page")


# -- URL validation and SSRF -------------------------------------------------
@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://example.org/page", "blocked_scheme_not_allowed"),
        ("https://other.example.net/page", "blocked_domain_not_approved"),
        ("https://user:pw@example.org/", "blocked_credentials_in_url"),
        ("https://example.org:8443/", "blocked_port_not_allowed"),
        ("file:///etc/passwd", "blocked_scheme_not_allowed"),
    ],
)
def test_disallowed_urls_are_blocked_before_any_request(url: str, code: str) -> None:
    web = FakeWeb()
    fetcher = make_fetcher(web)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(url, domains=DOMAINS, kind="page")
    assert info.value.code == code
    assert web.requests == []
    assert fetcher.events[-1].outcome == "blocked"


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "fd00::1"])
def test_private_resolution_is_blocked(address: str) -> None:
    web = FakeWeb()
    fetcher = make_fetcher(web, resolver=lambda _host: [address])
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "blocked_non_public_address"
    assert web.requests == []


def test_mixed_public_and_private_resolution_is_blocked() -> None:
    fetcher = make_fetcher(FakeWeb(), resolver=lambda _host: ["93.184.216.34", "192.168.1.1"])
    with pytest.raises(FetchError, match="non-public"):
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")


def test_pinned_backend_rejects_private_address_at_connect_time() -> None:
    # DNS rebinding: validation saw a public address, the connection would not.
    backend = PinnedDnsBackend(resolver=lambda _host: ["127.0.0.1"])
    with pytest.raises(httpcore.ConnectError, match="non-public"):
        backend.connect_tcp("example.org", 443, timeout=1.0)


def test_pinned_backend_rejects_unresolvable_host() -> None:
    def fail(_host: str) -> list[str]:
        raise OSError("no such host")

    with pytest.raises(httpcore.ConnectError, match="could not resolve"):
        PinnedDnsBackend(resolver=fail).connect_tcp("example.org", 443, timeout=1.0)


# -- redirects ------------------------------------------------------------------
def test_redirect_to_unapproved_domain_is_blocked() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(302, headers={"location": "https://evil.example.net/x"}))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "blocked_domain_not_approved"
    assert "https://evil.example.net/x" not in web.urls()


def test_redirect_downgrade_to_http_is_blocked() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(301, headers={"location": "http://example.org/page"}))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "blocked_scheme_not_allowed"


def test_redirects_are_followed_within_limit_and_recorded() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(301, headers={"location": "/moved"}))
    web.page("https://example.org/moved", "<title>Moved</title>")
    fetcher = make_fetcher(web)
    result = fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert result.final_url == "https://example.org/moved"
    assert result.redirects == (PAGE,)
    assert any(e.action == "redirect" for e in fetcher.events)


def test_redirect_loop_hits_limit() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(302, headers={"location": "/b"}))
    web.add("https://example.org/b", httpx.Response(302, headers={"location": "/page"}))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "too_many_redirects"


def test_redirect_without_location_fails() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(302))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "redirect_without_location"


# -- status handling, retries and politeness ----------------------------------------
def test_conditional_request_returns_not_modified() -> None:
    web = FakeWeb()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["if-none-match"] == '"v1"'
        assert request.headers["if-modified-since"] == "Tue, 01 Dec 2026 00:00:00 GMT"
        return httpx.Response(304)

    web.add(PAGE, handler)
    fetcher = make_fetcher(web)
    result = fetcher.fetch(
        PAGE, domains=DOMAINS, kind="page", conditional=('"v1"', "Tue, 01 Dec 2026 00:00:00 GMT")
    )
    assert result.not_modified
    assert fetcher.events[-1].outcome == "not_modified"


def test_retry_after_is_honoured_then_succeeds() -> None:
    web = FakeWeb()
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, headers={"retry-after": "7"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="ok")

    web.add(PAGE, handler)
    clock = FakeClock()
    fetcher = make_fetcher(web, clock)
    result = fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert result.status == 200
    assert calls["n"] == 2
    assert 7.0 in clock.sleeps


def test_retry_after_longer_than_limit_gives_up() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(429, headers={"retry-after": "3600"}))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "retry_after_too_long"
    assert len(web.requests) == 1


def test_persistent_unavailability_stops_after_max_attempts() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(502))
    fetcher = make_fetcher(web, max_attempts=3)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "http_error"
    assert info.value.http_status == 502
    assert len(web.requests) == 3


def test_internal_server_error_is_not_retried() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(500))
    with pytest.raises(FetchError):
        _fetch(web)
    assert len(web.requests) == 1


def test_timeouts_are_retried_then_reported() -> None:
    web = FakeWeb()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    web.add(PAGE, handler)
    fetcher = make_fetcher(web, max_attempts=2)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "timeout"
    assert len(web.requests) == 2


def test_client_errors_are_not_retried() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(404))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.http_status == 404
    assert len(web.requests) == 1


def test_unexpected_content_type_is_rejected() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"))
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "unexpected_content_type"


def test_request_budget_is_enforced() -> None:
    web = FakeWeb()
    web.page(PAGE, "<p>x</p>")
    fetcher = make_fetcher(web, max_requests_per_run=2)
    fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    with pytest.raises(BudgetExhaustedError):
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert len(web.requests) == 2


def test_cancellation_stops_before_the_next_request() -> None:
    web = FakeWeb()
    web.page(PAGE, "<p>x</p>")
    fetcher = make_fetcher(web)
    fetcher.is_cancelled = lambda: True
    with pytest.raises(CancelledError):
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert web.requests == []


def test_rate_limiter_spaces_requests_per_host() -> None:
    clock = FakeClock()
    limiter = HostRateLimiter(2.0, clock=clock.clock, sleep=clock.sleep)
    assert limiter.wait("a.example") == 0
    assert limiter.wait("a.example") == pytest.approx(2.0)
    assert limiter.wait("b.example") == 0  # other hosts are independent
    limiter.defer("a.example", 10.0)
    assert limiter.wait("a.example") == pytest.approx(10.0)
    limiter.set_interval("a.example", 0.5)  # never below the default
    assert limiter.interval("a.example") == 2.0


def test_user_agent_identifies_the_bot() -> None:
    web = FakeWeb()
    web.page(PAGE, "<p>x</p>")
    _fetch(web)
    assert web.requests[0].headers["user-agent"].startswith("ExamPilotAI-DiscoveryBot/")
    assert "authorization" not in web.requests[0].headers
    assert "cookie" not in web.requests[0].headers


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), ("", None), ("12", 12.0), ("soon", None)],
)
def test_parse_retry_after(value: str | None, expected: float | None) -> None:
    assert parse_retry_after(value) == expected


# -- size limits and decompression bombs ----------------------------------------------
def test_declared_oversize_body_is_rejected() -> None:
    web = FakeWeb()
    web.add(
        PAGE,
        httpx.Response(200, headers={"content-type": "text/html", "content-length": "999999"}),
    )
    fetcher = make_fetcher(web, max_response_bytes=1000)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "response_too_large"


def test_streamed_oversize_body_is_rejected() -> None:
    web = FakeWeb()
    web.add(PAGE, httpx.Response(200, headers={"content-type": "text/html"}, content=b"a" * 5000))
    fetcher = make_fetcher(web, max_response_bytes=1000)
    with pytest.raises(FetchError, match="size limit"):
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")


def test_gzip_bomb_is_stopped_at_the_limit() -> None:
    bomb = gzip.compress(b"\0" * 5_000_000)
    assert len(bomb) < 10_000
    web = FakeWeb()
    web.add(
        PAGE,
        httpx.Response(
            200, headers={"content-type": "text/html", "content-encoding": "gzip"}, content=bomb
        ),
    )
    fetcher = make_fetcher(web, max_response_bytes=100_000)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "response_too_large"


def test_gzip_body_within_limit_is_decoded() -> None:
    web = FakeWeb()
    web.add(
        PAGE,
        httpx.Response(
            200,
            headers={"content-type": "text/html", "content-encoding": "gzip"},
            content=gzip.compress(b"<title>Hello</title>"),
        ),
    )
    fetcher = make_fetcher(web)
    assert fetcher.fetch(PAGE, domains=DOMAINS, kind="page").body == b"<title>Hello</title>"


def test_raw_deflate_is_accepted() -> None:
    compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    raw = compressor.compress(b"<p>deflated</p>") + compressor.flush()
    web = FakeWeb()
    web.add(
        PAGE,
        httpx.Response(
            200, headers={"content-type": "text/html", "content-encoding": "deflate"}, content=raw
        ),
    )
    assert make_fetcher(web).fetch(PAGE, domains=DOMAINS, kind="page").body == b"<p>deflated</p>"


def test_unsupported_content_encoding_is_rejected() -> None:
    web = FakeWeb()
    web.add(
        PAGE,
        httpx.Response(
            200, headers={"content-type": "text/html", "content-encoding": "br"}, content=b"x"
        ),
    )
    with pytest.raises(FetchError) as info:
        _fetch(web)
    assert info.value.code == "unsupported_content_encoding"


def test_bounded_gunzip_limits_sitemap_files() -> None:
    assert bounded_gunzip(gzip.compress(b"abc"), 10) == b"abc"
    with pytest.raises(FetchError):
        bounded_gunzip(gzip.compress(b"x" * 1000), 100)


# -- robots.txt -----------------------------------------------------------------
def _robots_fetcher(web: FakeWeb, **limits: object) -> tuple[RobotsPolicy, SafeFetcher]:
    fetcher = make_fetcher(web, **limits)
    robots = RobotsPolicy(fetcher, DOMAINS)
    fetcher.robots_check = robots.check
    return robots, fetcher


def test_robots_disallow_blocks_request() -> None:
    web = FakeWeb()
    web.add(
        "https://example.org/robots.txt",
        httpx.Response(200, text="User-agent: *\nDisallow: /private/\n"),
    )
    web.page("https://example.org/private/x", "secret")
    robots, fetcher = _robots_fetcher(web)
    with pytest.raises(FetchError) as info:
        fetcher.fetch("https://example.org/private/x", domains=DOMAINS, kind="page")
    assert info.value.code == "blocked_robots_txt"
    assert "https://example.org/private/x" not in web.urls()
    assert robots.summary() == "partially_allowed"


def test_robots_rules_for_our_agent_apply() -> None:
    web = FakeWeb()
    web.add(
        "https://example.org/robots.txt",
        httpx.Response(200, text="User-agent: ExamPilotAI-DiscoveryBot\nDisallow: /\n"),
    )
    robots, _fetcher = _robots_fetcher(web)
    assert robots.check(PAGE) == (False, "disallowed by robots.txt")


def test_robots_missing_allows_crawling() -> None:
    web = FakeWeb()
    robots, _ = _robots_fetcher(web)
    assert robots.check(PAGE) == (True, None)
    assert robots.summary() == "allowed"


@pytest.mark.parametrize(("status", "state"), [(401, "disallowed"), (403, "disallowed")])
def test_robots_forbidden_means_disallow(status: int, state: str) -> None:
    web = FakeWeb()
    web.add("https://example.org/robots.txt", httpx.Response(status))
    robots, _ = _robots_fetcher(web)
    allowed, _reason = robots.check(PAGE)
    assert not allowed
    assert robots.states["https://example.org"] == state


def test_robots_server_error_means_disallow() -> None:
    web = FakeWeb()
    web.add("https://example.org/robots.txt", httpx.Response(503))
    robots, _ = _robots_fetcher(web, max_attempts=1)
    assert robots.check(PAGE)[0] is False
    assert robots.summary() == "unavailable"


def test_robots_crawl_delay_is_applied() -> None:
    web = FakeWeb()
    web.add(
        "https://example.org/robots.txt",
        httpx.Response(200, text="User-agent: *\nCrawl-delay: 9\nAllow: /\n"),
    )
    robots, fetcher = _robots_fetcher(web)
    assert robots.check(PAGE)[0]
    assert fetcher.rate_limiter is not None
    assert fetcher.rate_limiter.interval("example.org") == 9.0


def test_robots_crawl_delay_too_long_blocks_host() -> None:
    web = FakeWeb()
    web.add(
        "https://example.org/robots.txt",
        httpx.Response(200, text="User-agent: *\nCrawl-delay: 600\n"),
    )
    robots, _ = _robots_fetcher(web)
    allowed, reason = robots.check(PAGE)
    assert not allowed
    assert reason is not None
    assert "crawl delay" in reason


def test_robots_is_fetched_once_per_origin() -> None:
    web = FakeWeb()
    web.page(PAGE, "<p>x</p>")
    web.page("https://example.org/other", "<p>y</p>")
    _, fetcher = _robots_fetcher(web)
    fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    fetcher.fetch("https://example.org/other", domains=DOMAINS, kind="page")
    assert web.urls().count("https://example.org/robots.txt") == 1


def test_redirect_target_is_checked_against_robots() -> None:
    web = FakeWeb()
    web.add(
        "https://example.org/robots.txt",
        httpx.Response(200, text="User-agent: *\nDisallow: /private/\n"),
    )
    web.add(PAGE, httpx.Response(302, headers={"location": "/private/doc"}))
    _, fetcher = _robots_fetcher(web)
    with pytest.raises(FetchError) as info:
        fetcher.fetch(PAGE, domains=DOMAINS, kind="page")
    assert info.value.code == "blocked_robots_txt"
    assert "https://example.org/private/doc" not in web.urls()
