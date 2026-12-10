"""Sitemap and RSS/Atom parsing with ``defusedxml``.

``forbid_dtd=True`` rejects any document with a DTD, which blocks external
entities (XXE) and entity-expansion bombs; sitemaps and feeds never need one.
Namespaces are ignored so slightly non-standard documents still parse.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as SafeET
from defusedxml import DefusedXmlException

from data_pipeline.discovery.models import MAX_DESCRIPTION_LENGTH, MAX_TITLE_LENGTH
from data_pipeline.discovery.parsers import clean_text, html_to_text


class XmlParseError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _local(tag: object) -> str:
    # Comments and processing instructions have a callable, not a string, tag.
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _parse(data: bytes) -> Element:
    try:
        root = SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise XmlParseError("unsafe_xml", f"rejected unsafe XML ({type(exc).__name__})") from exc
    except SafeET.ParseError as exc:
        raise XmlParseError("malformed_xml", "document is not well-formed XML") from exc
    return root


def _child_text(element: Element, name: str) -> str | None:
    for child in element:
        if _local(child.tag) == name:
            return (child.text or "").strip() or None
    return None


# ---------------------------------------------------------------- sitemaps
@dataclass(frozen=True, slots=True)
class SitemapEntry:
    url: str
    lastmod: str | None


@dataclass(slots=True)
class Sitemap:
    is_index: bool
    entries: list[SitemapEntry] = field(default_factory=list[SitemapEntry])
    truncated: bool = False


def parse_sitemap(data: bytes, *, max_entries: int) -> Sitemap:
    root = _parse(data)
    kind = _local(root.tag)
    if kind not in ("urlset", "sitemapindex"):
        raise XmlParseError("not_a_sitemap", f"unexpected root element {kind!r}")
    result = Sitemap(is_index=kind == "sitemapindex")
    item_tag = "sitemap" if result.is_index else "url"
    for child in root:
        if _local(child.tag) != item_tag:
            continue
        loc = _child_text(child, "loc")
        if not loc:
            continue
        if len(result.entries) >= max_entries:
            result.truncated = True
            break
        result.entries.append(SitemapEntry(loc[:2000], _child_text(child, "lastmod")))
    return result


# ---------------------------------------------------------------- feeds
@dataclass(frozen=True, slots=True)
class FeedEntry:
    url: str
    title: str | None
    summary: str | None
    published: str | None


@dataclass(slots=True)
class Feed:
    title: str | None
    entries: list[FeedEntry] = field(default_factory=list[FeedEntry])
    truncated: bool = False


def _atom_link(entry: Element) -> str | None:
    fallback: str | None = None
    for child in entry:
        if _local(child.tag) != "link":
            continue
        href = child.get("href")
        if not href:
            continue
        rel = child.get("rel", "alternate")
        if rel == "alternate":
            return href
        fallback = fallback or href
    return fallback


def parse_feed(data: bytes, *, max_entries: int) -> Feed:
    root = _parse(data)
    kind = _local(root.tag)
    if kind == "rss":
        channel = next((c for c in root if _local(c.tag) == "channel"), None)
        if channel is None:
            raise XmlParseError("malformed_feed", "RSS document has no channel")
        feed = Feed(title=clean_text(_child_text(channel, "title"), MAX_TITLE_LENGTH))
        items = [c for c in channel if _local(c.tag) == "item"]
        for item in items:
            link = _child_text(item, "link")
            if not link:
                continue
            if len(feed.entries) >= max_entries:
                feed.truncated = True
                break
            feed.entries.append(
                FeedEntry(
                    url=link[:2000],
                    title=clean_text(_child_text(item, "title"), MAX_TITLE_LENGTH),
                    summary=html_to_text(_child_text(item, "description"), MAX_DESCRIPTION_LENGTH),
                    published=_child_text(item, "pubdate") or _child_text(item, "date"),
                )
            )
        return feed
    if kind == "feed":
        feed = Feed(title=clean_text(_child_text(root, "title"), MAX_TITLE_LENGTH))
        for entry in (c for c in root if _local(c.tag) == "entry"):
            link = _atom_link(entry)
            if not link:
                continue
            if len(feed.entries) >= max_entries:
                feed.truncated = True
                break
            feed.entries.append(
                FeedEntry(
                    url=link[:2000],
                    title=clean_text(_child_text(entry, "title"), MAX_TITLE_LENGTH),
                    summary=html_to_text(_child_text(entry, "summary"), MAX_DESCRIPTION_LENGTH),
                    published=_child_text(entry, "published") or _child_text(entry, "updated"),
                )
            )
        return feed
    raise XmlParseError("unsupported_feed_format", f"unsupported feed root {kind!r}")
