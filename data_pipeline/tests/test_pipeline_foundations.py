"""File-type validation, checksums/de-duplication, policy limits and the source registry."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from data_pipeline.acquisition.audit import InMemoryAuditSink
from data_pipeline.acquisition.policy import AcquisitionPolicy, RetryPolicy
from data_pipeline.acquisition.url_policy import validate_outbound_url
from data_pipeline.deduplication.checksums import DuplicateIndex, sha256_bytes, sha256_file
from data_pipeline.source_registry.link_check import LinkChecker
from data_pipeline.source_registry.loader import (
    RegistryValidationError,
    load_registry,
    parse_registry,
)
from data_pipeline.validators.file_types import FileKind, sniff, validate_file_type

DOCS = frozenset({FileKind.PDF, FileKind.HTML, FileKind.TEXT, FileKind.JSON})


@pytest.mark.parametrize(
    ("head", "kind"),
    [
        (b"%PDF-1.7\n...", FileKind.PDF),
        (b"\x89PNG\r\n\x1a\n....", FileKind.PNG),
        (b"PK\x03\x04....", FileKind.ZIP),
        (b"MZ\x90\x00", FileKind.EXECUTABLE),
        (b"\x7fELF\x02", FileKind.EXECUTABLE),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", FileKind.WAV),
        (b"<!DOCTYPE html><html>", FileKind.HTML),
        (b'{"a": 1}', FileKind.JSON),
        ("বাংলা টেক্সট".encode(), FileKind.TEXT),
        (b"\xff\xfe\x00\x00\x01binary", FileKind.UNKNOWN),
    ],
)
def test_sniffing(head: bytes, kind: FileKind) -> None:
    assert sniff(head) is kind


def test_executable_disguised_as_pdf_is_rejected() -> None:
    verdict = validate_file_type(b"MZ\x90\x00", "application/pdf", DOCS)
    assert not verdict.accepted
    assert verdict.reason == "executable content is never accepted"


def test_declared_type_mismatch_is_rejected() -> None:
    verdict = validate_file_type(b"%PDF-1.4", "text/html", DOCS)
    assert not verdict.accepted
    assert "does not match" in (verdict.reason or "")


def test_disallowed_kind_is_rejected_and_valid_pdf_accepted() -> None:
    assert not validate_file_type(b"\x89PNG\r\n\x1a\n", "image/png", DOCS).accepted
    assert validate_file_type(b"%PDF-1.4", "application/pdf; qs=1", DOCS).accepted
    assert validate_file_type(b'{"x": 1}', "text/plain", DOCS).accepted


def test_checksums(tmp_path: Path) -> None:
    file = tmp_path / "a.bin"
    file.write_bytes(b"exampilot")
    assert sha256_file(file) == sha256_bytes(b"exampilot")
    assert len(sha256_bytes(b"")) == 64


def test_duplicate_index_detects_url_and_content() -> None:
    index = DuplicateIndex()
    index.add("r1", url="https://Example.org/a?utm_source=x", checksum="AB" * 32)
    assert index.find(url="https://example.org/a") is not None
    match = index.find(url="https://example.org/other", checksum="ab" * 32)
    assert match is not None
    assert match.reason == "same_content"
    with pytest.raises(ValueError, match="duplicate"):
        index.add("r2", url="https://example.org/a")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"connect_timeout_seconds": 0},
        {"read_timeout_seconds": 1000},
        {"max_bytes": 0},
        {"max_redirects": 50},
        {"min_seconds_between_requests_per_host": 0.1},
        {"respect_robots_txt": False},
    ],
)
def test_acquisition_policy_rejects_unsafe_limits(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        AcquisitionPolicy(**kwargs)  # pyright: ignore[reportArgumentType]


def test_retry_policy_backoff() -> None:
    policy = RetryPolicy(base_delay_seconds=1, max_delay_seconds=5)
    assert [policy.delay_for(n) for n in (1, 2, 3, 4)] == [1, 2, 4, 5]
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)


# ---------------------------------------------------------------- source registry
def test_bundled_registry_is_valid() -> None:
    registry = load_registry()
    assert len(registry.sources) >= 100
    assert all(s.base_url.startswith("https://") for s in registry.sources)
    assert all(s.licensing_notes for s in registry.sources)
    partners = {s.slug for s in registry.sources if s.is_potential_licensing_partner}
    assert {"british-council-bangladesh", "idp-ielts-bangladesh", "cambridge-english"} <= partners
    # Commercial platforms are registered but never crawled.
    commercial = [s for s in registry.sources if s.category == "commercial_platform"]
    assert commercial
    assert all(s.crawl_policy == "none" and s.discovery is None for s in commercial)
    # Every category of the Phase 1.2 source directory is represented.
    assert {s.category for s in registry.sources} >= {
        "english_proficiency",
        "university_admission",
        "national_academic",
        "government_employment",
        "international_exam",
        "open_educational_resource",
        "research_dataset",
        "current_affairs",
        "commercial_platform",
    }


def _entry(slug: str, url: str) -> dict[str, object]:
    return {
        "slug": slug,
        "name": "Name",
        "organization": "Org",
        "base_url": url,
        "source_type": "other",
        "licensing_notes": "Not reviewed.",
    }


def test_registry_rejects_duplicates() -> None:
    raw = {
        "schema_version": 1,
        "sources": [
            _entry("aa", "https://example.org/"),
            _entry("aa", "https://example.net/"),
            _entry("cc", "https://EXAMPLE.org"),
        ],
    }
    with pytest.raises(RegistryValidationError) as excinfo:
        parse_registry(raw)
    assert "duplicate slug: aa" in excinfo.value.problems
    assert "duplicate base_url: https://example.org/" in excinfo.value.problems


@pytest.mark.parametrize(
    "mutation",
    [
        {"base_url": "http://insecure.example/"},
        {"slug": "Bad_Slug"},
        {"source_type": "made_up"},
        {"country": "Bangladesh"},
        {"languages": ["english"]},
        {"unexpected": True},
        {"exam_codes": ["made-up-exam"]},
        {"subject_codes": ["alchemy"]},
        {"geographic_relevance": ["Bangladesh"]},
        {"approved_domains": ["localhost"]},
        {"crawl_policy": "feeds_and_sitemaps"},  # a crawl policy needs approved domains
        {
            "category": "commercial_platform",
            "crawl_policy": "api_only",
            "approved_domains": ["example.org"],
        },
        {
            "crawl_policy": "api_only",
            "approved_domains": ["example.org"],
            "discovery": {"methods": [{"type": "sitemap", "urls": ["https://example.org/s.xml"]}]},
        },
        {
            "crawl_policy": "feeds_and_sitemaps",
            "approved_domains": ["example.org"],
            "discovery": {
                "methods": [{"type": "sitemap", "urls": ["https://evil.example.net/s.xml"]}]
            },
        },
        {"url_verification": {"status": "reachable"}},  # an observation needs a date
    ],
)
def test_registry_entry_validation(mutation: dict[str, object]) -> None:
    entry = _entry("ok", "https://example.org/")
    entry.update(mutation)
    with pytest.raises(RegistryValidationError):
        parse_registry({"schema_version": 1, "sources": [entry]})


# ---------------------------------------------------------------- link checker (no network)
def _checker(handler: httpx.MockTransport) -> tuple[LinkChecker, InMemoryAuditSink]:
    audit = InMemoryAuditSink()
    client = httpx.Client(transport=handler, follow_redirects=False)
    checker = LinkChecker(
        client,
        audit=audit,
        validate=lambda url: validate_outbound_url(
            url, approved_domains=None, resolver=lambda _h: ["93.184.216.34"]
        ),
        sleep=lambda _s: None,
    )
    return checker, audit


def test_link_checker_follows_validated_redirects() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "old.example":
            return httpx.Response(301, headers={"location": "https://new.example/home"})
        return httpx.Response(200)

    checker, audit = _checker(httpx.MockTransport(handler))
    result = checker.check("demo", "https://old.example/")
    assert result.status == "redirected"
    assert result.final_url == "https://new.example/home"
    assert audit.events[-1].outcome == "succeeded"


def test_link_checker_blocks_redirect_to_internal_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "https://127.0.0.1/admin"})

    checker, audit = _checker(httpx.MockTransport(handler))
    result = checker.check("demo", "https://public.example/")
    assert result.status == "blocked_by_policy"
    assert result.detail == "non_public_address"
    assert audit.events[-1].outcome == "blocked"


def test_link_checker_respects_robots_txt() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200)

    checker, _ = _checker(httpx.MockTransport(handler))
    assert checker.check("demo", "https://example.org/page").status == "blocked_by_policy"
    assert requested == ["/robots.txt"]  # the page itself was never requested


def test_link_checker_falls_back_to_ranged_get_and_reports_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.method == "HEAD":
            return httpx.Response(405)
        if request.url.path == "/missing":
            return httpx.Response(404)
        assert request.headers["Range"] == "bytes=0-0"
        return httpx.Response(206)

    checker, _ = _checker(httpx.MockTransport(handler))
    assert checker.check("a", "https://example.org/ok").status == "reachable"
    missing = checker.check("b", "https://example.org/missing")
    assert (missing.status, missing.http_status) == ("unreachable", 404)


def test_link_checker_handles_network_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    checker, _ = _checker(httpx.MockTransport(handler))
    result = checker.check("down", "https://example.org/")
    assert result.status == "unreachable"
    assert result.detail == "ConnectError"
