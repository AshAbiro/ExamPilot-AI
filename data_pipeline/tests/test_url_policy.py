"""URL normalisation, approved domains and SSRF protection."""

from __future__ import annotations

import pytest

from data_pipeline.acquisition.url_policy import (
    UrlPolicyError,
    host_in_domains,
    normalize_url,
    validate_outbound_url,
)


def public(_host: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTPS://Example.ORG", "https://example.org/"),
        ("https://example.org:443/a?b=1#frag", "https://example.org/a?b=1"),
        ("http://example.org:80/", "http://example.org/"),
        ("https://example.org:8443/x", "https://example.org:8443/x"),
        ("https://example.org/p?utm_source=x&id=7&fbclid=y", "https://example.org/p?id=7"),
        ("https://example.org./x", "https://example.org/x"),
    ],
)
def test_normalize_url(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


def test_normalize_rejects_credentials() -> None:
    with pytest.raises(UrlPolicyError) as excinfo:
        normalize_url("https://user:pw@example.org/")
    assert excinfo.value.code == "credentials_in_url"


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://example.org/", "scheme_not_allowed"),
        ("ftp://example.org/", "scheme_not_allowed"),
        ("file:///etc/passwd", "scheme_not_allowed"),
        ("https://user:pw@example.org/", "credentials_in_url"),
        ("https://example.org:8443/", "port_not_allowed"),
        ("https://127.0.0.1/", "non_public_address"),
        ("https://10.0.0.5/", "non_public_address"),
        ("https://169.254.169.254/latest/meta-data", "non_public_address"),
        ("https://[::1]/", "non_public_address"),
        ("https://[::ffff:127.0.0.1]/", "non_public_address"),
        ("https://0.0.0.0/", "non_public_address"),
    ],
)
def test_ssrf_and_scheme_rules(url: str, code: str) -> None:
    with pytest.raises(UrlPolicyError) as excinfo:
        validate_outbound_url(url, approved_domains=None, resolver=public)
    assert excinfo.value.code == code


def test_hostname_resolving_to_private_address_is_blocked() -> None:
    with pytest.raises(UrlPolicyError) as excinfo:
        validate_outbound_url(
            "https://internal.example/", approved_domains=None, resolver=lambda _h: ["192.168.1.4"]
        )
    assert excinfo.value.code == "non_public_address"


def test_any_private_address_among_several_blocks() -> None:
    with pytest.raises(UrlPolicyError):
        validate_outbound_url(
            "https://mixed.example/",
            approved_domains=None,
            resolver=lambda _h: ["93.184.216.34", "127.0.0.1"],
        )


def test_dns_failure_is_reported() -> None:
    def broken(_host: str) -> list[str]:
        raise OSError("no such host")

    with pytest.raises(UrlPolicyError) as excinfo:
        validate_outbound_url("https://nx.example/", approved_domains=None, resolver=broken)
    assert excinfo.value.code == "dns_failure"


def test_approved_domain_list() -> None:
    ok = validate_outbound_url(
        "https://www.bracu.ac.bd/admissions", approved_domains=["bracu.ac.bd"], resolver=public
    )
    assert ok.host == "www.bracu.ac.bd"
    with pytest.raises(UrlPolicyError) as excinfo:
        validate_outbound_url(
            "https://bracu.ac.bd.evil.example/", approved_domains=["bracu.ac.bd"], resolver=public
        )
    assert excinfo.value.code == "domain_not_approved"


def test_host_in_domains_requires_label_boundary() -> None:
    assert host_in_domains("a.ielts.org", ["ielts.org"])
    assert host_in_domains("ielts.org", ["ielts.org"])
    assert not host_in_domains("notielts.org", ["ielts.org"])
