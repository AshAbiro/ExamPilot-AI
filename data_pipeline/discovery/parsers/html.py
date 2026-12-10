"""HTML metadata and link extraction with the standard library parser.

``html.parser`` tolerates malformed markup and never executes scripts or
loads anything. Output is capped: at most ``max_links`` links, short titles.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from data_pipeline.discovery.models import MAX_DESCRIPTION_LENGTH, MAX_TITLE_LENGTH
from data_pipeline.discovery.parsers import clean_text

_DATE_META = (
    "article:published_time",
    "og:published_time",
    "datepublished",
    "date",
    "dc.date",
    "dc.date.issued",
    "citation_publication_date",
)

_FEED_TYPES = ("application/rss+xml", "application/atom+xml")


@dataclass(frozen=True, slots=True)
class PageLink:
    url: str
    text: str | None


@dataclass(slots=True)
class PageMetadata:
    title: str | None = None
    description: str | None = None
    language: str | None = None
    canonical_url: str | None = None
    published: str | None = None
    noindex: bool = False
    nofollow: bool = False
    links: list[PageLink] = field(default_factory=list[PageLink])
    feed_urls: list[str] = field(default_factory=list[str])
    links_truncated: bool = False


class _PageParser(HTMLParser):
    def __init__(self, base_url: str, max_links: int) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.max_links = max_links
        self.meta = PageMetadata()
        self._title_parts: list[str] = []
        self._in_title = False
        self._anchor_href: str | None = None
        self._anchor_text: list[str] = []
        self._og_title: str | None = None
        self._seen: set[str] = set()

    def _resolve(self, href: str | None) -> str | None:
        if not href:
            return None
        href = href.strip()
        if href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            return None
        url = urljoin(self.base_url, href)
        return url if urlsplit(url).scheme in ("http", "https") else None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag == "html" and values.get("lang"):
            self.meta.language = values["lang"][:20]
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            self._handle_meta(values)
        elif tag == "link":
            self._handle_link(values)
        elif tag == "a":
            self._anchor_href = self._resolve(values.get("href"))
            self._anchor_text = []
            if self._anchor_href and "nofollow" in values.get("rel", "").lower().split():
                self._anchor_href = None

    def _handle_meta(self, values: dict[str, str]) -> None:
        key = (values.get("name") or values.get("property") or values.get("itemprop") or "").lower()
        content = values.get("content")
        if not content:
            return
        if key in ("description", "og:description") and self.meta.description is None:
            self.meta.description = clean_text(content, MAX_DESCRIPTION_LENGTH)
        elif key == "og:title":
            self._og_title = clean_text(content, MAX_TITLE_LENGTH)
        elif key in _DATE_META and self.meta.published is None:
            self.meta.published = content[:40]
        elif key == "robots":
            directives = {d.strip().lower() for d in content.split(",")}
            blocked_all = "none" in directives
            self.meta.noindex = self.meta.noindex or "noindex" in directives or blocked_all
            self.meta.nofollow = self.meta.nofollow or "nofollow" in directives or blocked_all

    def _handle_link(self, values: dict[str, str]) -> None:
        rel = values.get("rel", "").lower().split()
        href = self._resolve(values.get("href"))
        if not href:
            return
        if "canonical" in rel:
            self.meta.canonical_url = href
        elif "alternate" in rel and values.get("type", "").lower() in _FEED_TYPES:
            self.meta.feed_urls.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._anchor_href is not None:
            url = self._anchor_href
            self._anchor_href = None
            if url in self._seen:
                return
            if len(self.meta.links) >= self.max_links:
                self.meta.links_truncated = True
                return
            self._seen.add(url)
            text = clean_text(" ".join(self._anchor_text), MAX_TITLE_LENGTH)
            self.meta.links.append(PageLink(url, text))

    def handle_data(self, data: str) -> None:
        if self._in_title and sum(len(p) for p in self._title_parts) < 2000:
            self._title_parts.append(data)
        if self._anchor_href is not None and sum(len(p) for p in self._anchor_text) < 1000:
            self._anchor_text.append(data)

    def finish(self) -> PageMetadata:
        title = clean_text(" ".join(self._title_parts), MAX_TITLE_LENGTH)
        self.meta.title = title or self._og_title
        return self.meta


def parse_html(text: str, base_url: str, *, max_links: int = 2000) -> PageMetadata:
    parser = _PageParser(base_url, max_links)
    # The parser is linear-time; still, cap the input it sees.
    parser.feed(text[:5_000_000])
    parser.close()
    return parser.finish()
