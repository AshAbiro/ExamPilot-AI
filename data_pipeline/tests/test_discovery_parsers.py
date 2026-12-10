"""Parsers: HTML metadata, sitemaps, RSS/Atom feeds (with XML attack rejection), API payloads."""

from __future__ import annotations

from datetime import date

import pytest

from data_pipeline.discovery.parsers import clean_text, html_to_text, parse_date
from data_pipeline.discovery.parsers.api import (
    ApiParseError,
    parse_github_repository,
    parse_huggingface_dataset,
)
from data_pipeline.discovery.parsers.html import parse_html
from data_pipeline.discovery.parsers.xml import XmlParseError, parse_feed, parse_sitemap

BASE = "https://example.org/section/index.html"


# -- text helpers ------------------------------------------------------------------
def test_clean_text_strips_controls_and_caps_length() -> None:
    assert clean_text("  a\x00b\u200b  c \n d ", 100) == "ab c d"
    assert clean_text("", 10) is None
    assert clean_text(None, 10) is None
    capped = clean_text("x" * 50, 10)
    assert capped is not None
    assert len(capped) == 10
    assert capped.endswith("…")


def test_html_to_text_drops_markup_and_scripts() -> None:
    text = html_to_text("<p>Hello <b>world</b></p><script>alert(1)</script>", 100)
    assert text == "Hello world"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-03-04", date(2026, 3, 4)),
        ("2026-03-04T10:00:00Z", date(2026, 3, 4)),
        ("Wed, 04 Mar 2026 10:00:00 GMT", date(2026, 3, 4)),
        ("04/03/2026", None),  # ambiguous day/month: never guessed
        ("2026-13-40", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_date_never_guesses(value: str | None, expected: date | None) -> None:
    assert parse_date(value) == expected


# -- HTML ----------------------------------------------------------------------------
def test_parse_html_reads_metadata_and_links() -> None:
    html = """<!doctype html><html lang="bn-BD"><head>
      <title>  HSC  Routine 2026 </title>
      <meta name="description" content="Official routine">
      <meta property="article:published_time" content="2026-01-15T08:00:00Z">
      <link rel="canonical" href="/section/routine">
      <link rel="alternate" type="application/rss+xml" href="/feed.xml">
    </head><body>
      <a href="notice.pdf">Notice <b>PDF</b></a>
      <a href="#top">Top</a>
      <a href="javascript:alert(1)">bad</a>
      <a href="mailto:x@example.org">mail</a>
      <a href="https://other.example.net/x" rel="nofollow">ext</a>
      <script>document.write('<a href="/hidden">x</a>')</script>
    </body></html>"""
    meta = parse_html(html, BASE)
    assert meta.title == "HSC Routine 2026"
    assert meta.description == "Official routine"
    assert meta.language == "bn-BD"
    assert meta.canonical_url == "https://example.org/section/routine"
    assert meta.published == "2026-01-15T08:00:00Z"
    assert meta.feed_urls == ["https://example.org/feed.xml"]
    assert [(link.url, link.text) for link in meta.links] == [
        ("https://example.org/section/notice.pdf", "Notice PDF")
    ]
    assert not meta.noindex
    assert not meta.nofollow


def test_parse_html_robots_meta() -> None:
    meta = parse_html('<meta name="robots" content="noindex, nofollow">', BASE)
    assert meta.noindex
    assert meta.nofollow
    assert parse_html('<meta name="robots" content="none">', BASE).nofollow


def test_parse_html_link_cap() -> None:
    html = "".join(f'<a href="/p{i}">p{i}</a>' for i in range(20))
    meta = parse_html(html, BASE, max_links=5)
    assert len(meta.links) == 5
    assert meta.links_truncated


def test_parse_html_og_title_fallback() -> None:
    meta = parse_html('<meta property="og:title" content="From OG">', BASE)
    assert meta.title == "From OG"


# -- sitemaps ------------------------------------------------------------------------
URLSET = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.org/a</loc><lastmod>2026-01-01</lastmod></url>
  <url><loc> https://example.org/b </loc></url>
  <url><lastmod>2026-01-01</lastmod></url>
</urlset>"""


def test_parse_sitemap_urlset() -> None:
    sitemap = parse_sitemap(URLSET, max_entries=10)
    assert not sitemap.is_index
    assert [(e.url, e.lastmod) for e in sitemap.entries] == [
        ("https://example.org/a", "2026-01-01"),
        ("https://example.org/b", None),
    ]
    assert not sitemap.truncated


def test_parse_sitemap_index_and_truncation() -> None:
    index = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.org/s1.xml</loc></sitemap>
      <sitemap><loc>https://example.org/s2.xml</loc></sitemap></sitemapindex>"""
    sitemap = parse_sitemap(index, max_entries=1)
    assert sitemap.is_index
    assert len(sitemap.entries) == 1
    assert sitemap.truncated


def test_parse_sitemap_rejects_other_documents() -> None:
    with pytest.raises(XmlParseError) as info:
        parse_sitemap(b"<html></html>", max_entries=10)
    assert info.value.code == "not_a_sitemap"
    with pytest.raises(XmlParseError) as info:
        parse_sitemap(b"<urlset><url>", max_entries=10)
    assert info.value.code == "malformed_xml"


XXE = b"""<?xml version="1.0"?>
<!DOCTYPE urlset [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<urlset><url><loc>&xxe;</loc></url></urlset>"""

BILLION_LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>
<rss><channel><title>&lol2;</title></channel></rss>"""


def test_xml_external_entities_are_rejected() -> None:
    with pytest.raises(XmlParseError) as info:
        parse_sitemap(XXE, max_entries=10)
    assert info.value.code == "unsafe_xml"


def test_xml_entity_expansion_is_rejected() -> None:
    with pytest.raises(XmlParseError) as info:
        parse_feed(BILLION_LAUGHS, max_entries=10)
    assert info.value.code == "unsafe_xml"


# -- feeds ---------------------------------------------------------------------------
def test_parse_rss_feed() -> None:
    rss = b"""<rss version="2.0"><channel><title>Notices</title>
      <item><title>Exam routine</title><link>https://example.org/n/1</link>
        <description>&lt;p&gt;Routine &lt;b&gt;published&lt;/b&gt;&lt;/p&gt;</description>
        <pubDate>Mon, 02 Feb 2026 10:00:00 GMT</pubDate></item>
      <item><title>No link</title></item>
      <item><title>Second</title><link>https://example.org/n/2</link></item>
    </channel></rss>"""
    feed = parse_feed(rss, max_entries=1)
    assert feed.title == "Notices"
    assert len(feed.entries) == 1
    entry = feed.entries[0]
    assert entry.url == "https://example.org/n/1"
    assert entry.summary == "Routine published"
    assert entry.published == "Mon, 02 Feb 2026 10:00:00 GMT"
    assert feed.truncated


def test_parse_atom_feed() -> None:
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Updates</title>
      <entry><title>Guide</title>
        <link rel="self" href="https://example.org/self"/>
        <link href="https://example.org/guide"/>
        <published>2026-02-01T00:00:00Z</published><summary>Study guide</summary></entry>
    </feed>"""
    feed = parse_feed(atom, max_entries=10)
    assert feed.entries[0].url == "https://example.org/guide"
    assert feed.entries[0].title == "Guide"


def test_parse_feed_rejects_unknown_root() -> None:
    with pytest.raises(XmlParseError):
        parse_feed(b"<urlset/>", max_entries=10)


# -- API payloads ----------------------------------------------------------------------
def test_parse_github_repository() -> None:
    meta = parse_github_repository(
        {
            "full_name": "Org/Exam-Data",
            "html_url": "https://github.com/Org/Exam-Data",
            "description": "Open exam dataset",
            "license": {"spdx_id": "CC-BY-4.0", "name": "Creative Commons"},
            "topics": ["education", "bangla", 3],
            "archived": True,
            "pushed_at": "2026-01-01T00:00:00Z",
        }
    )
    assert meta.external_id == "github:org/exam-data"
    assert meta.declared_license == "CC-BY-4.0"
    assert meta.keywords == ("education", "bangla")
    assert meta.access_note == "repository is archived"


def test_parse_github_noassertion_license_falls_back_to_name() -> None:
    meta = parse_github_repository(
        {
            "full_name": "o/r",
            "html_url": "https://github.com/o/r",
            "license": {"spdx_id": "NOASSERTION", "name": "Other"},
        }
    )
    assert meta.declared_license == "Other"


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"full_name": "o/r"},
        {"full_name": "o/r", "html_url": "https://evil.example/o/r"},
    ],
)
def test_parse_github_rejects_bad_payloads(payload: object) -> None:
    with pytest.raises(ApiParseError):
        parse_github_repository(payload)


def test_parse_huggingface_dataset() -> None:
    meta = parse_huggingface_dataset(
        {
            "id": "org/bangla-qa",
            "tags": ["language:bn", "language:en", "license:cc-by-sa-4.0", "task_categories:qa"],
            "cardData": {"pretty_name": "Bangla QA"},
            "gated": "auto",
        },
        "org/bangla-qa",
    )
    assert meta.external_id == "huggingface:org/bangla-qa"
    assert meta.url == "https://huggingface.co/datasets/org/bangla-qa"
    assert meta.title == "Bangla QA"
    assert meta.language_codes == ("bn", "en")
    assert meta.declared_license == "cc-by-sa-4.0"
    assert meta.keywords == ("qa",)
    assert meta.access_note is not None
    assert "gated" in meta.access_note


def test_parse_huggingface_card_license_wins_over_tags() -> None:
    meta = parse_huggingface_dataset(
        {"id": "o/d", "cardData": {"license": ["mit", "apache-2.0"]}, "tags": ["license:other"]},
        "o/d",
    )
    assert meta.declared_license == "mit, apache-2.0"


@pytest.mark.parametrize("flag", ["private", "disabled"])
def test_parse_huggingface_refuses_private_or_disabled(flag: str) -> None:
    with pytest.raises(ApiParseError):
        parse_huggingface_dataset({"id": "o/d", flag: True}, "o/d")
