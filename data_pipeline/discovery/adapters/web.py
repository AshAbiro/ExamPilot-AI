"""Web adapters: direct URLs, sitemaps, feeds and bounded HTML link discovery."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import ClassVar
from urllib.parse import urlsplit

from data_pipeline.discovery.adapters.base import AdapterContext, is_recoverable
from data_pipeline.discovery.config import (
    DirectUrlsConfig,
    FeedConfig,
    HtmlLinksConfig,
    SitemapConfig,
    path_matches,
)
from data_pipeline.discovery.http import FetchError, FetchResult, bounded_gunzip
from data_pipeline.discovery.models import DiscoveredItem, HttpMetadata, MethodName
from data_pipeline.discovery.parsers import parse_date
from data_pipeline.discovery.parsers.html import PageLink, parse_html
from data_pipeline.discovery.parsers.xml import (
    Sitemap,
    XmlParseError,
    parse_feed,
    parse_sitemap,
)

_HTML_TYPES = ("text/html", "application/xhtml+xml")
# The sitemap protocol allows at most 50,000 URLs per file. Filters apply to
# every listed URL; ``max_urls`` caps how many matches are emitted.
SITEMAP_PROTOCOL_MAX_URLS = 50_000


def _http(result: FetchResult) -> HttpMetadata:
    return HttpMetadata(
        status=result.status,
        final_url=result.final_url,
        etag=result.headers.get("etag"),
        last_modified=result.headers.get("last-modified"),
        content_type=result.content_type,
    )


class DirectUrlAdapter:
    """Metadata for listed URLs. Documents get a HEAD request only (never
    downloaded); HTML pages are fetched to read their title and description."""

    method: ClassVar[MethodName] = "direct_url"
    api_domains: ClassVar[tuple[str, ...]] = ()

    def discover(self, ctx: AdapterContext, config: DirectUrlsConfig) -> bool:
        complete = True
        for url in config.urls:
            canonical = ctx.canonical(url)
            if canonical is None:
                ctx.note("direct_url", url, "outside_approved_domains")
                complete = False
                continue
            ctx.take_page()
            conditional = ctx.conditional_for(canonical)
            try:
                head = ctx.fetcher.fetch(
                    canonical, domains=ctx.domains, kind="head", conditional=conditional
                )
            except FetchError as exc:
                if exc.http_status in (405, 501):
                    # HEAD not supported: record the URL without fetching the document.
                    ctx.emit(_item(ctx, url, canonical))
                    continue
                if not is_recoverable(exc):
                    raise
                complete = False
                continue
            title = description = language = None
            http = _http(head)
            if not head.not_modified and head.content_type in _HTML_TYPES:
                ctx.take_page()
                try:
                    page = ctx.fetcher.fetch(canonical, domains=ctx.domains, kind="page")
                except FetchError as exc:
                    if not is_recoverable(exc):
                        raise
                    complete = False
                else:
                    meta = parse_html(page.text(), page.final_url, max_links=0)
                    title, description, language = meta.title, meta.description, meta.language
                    http = _http(page)
            ctx.emit(
                _item(
                    ctx,
                    url,
                    canonical,
                    http=http,
                    title=title,
                    description=description,
                    language=language,
                )
            )
        return complete


def _item(
    ctx: AdapterContext,
    url: str,
    canonical: str,
    *,
    http: HttpMetadata | None = None,
    title: str | None = None,
    description: str | None = None,
    language: str | None = None,
    method: MethodName = "direct_url",
) -> DiscoveredItem:
    return DiscoveredItem(
        url=url,
        canonical_url=canonical,
        source_slug=ctx.spec.slug,
        method=method,
        discovered_at=ctx.now(),
        title=title,
        description=description,
        language_hint=language,
        http=http,
    )


class SitemapAdapter:
    method: ClassVar[MethodName] = "sitemap"
    api_domains: ClassVar[tuple[str, ...]] = ()

    def discover(self, ctx: AdapterContext, config: SitemapConfig) -> bool:
        queue: deque[str] = deque(config.urls)
        seen: set[str] = set()
        complete = True
        emitted = 0
        while queue:
            sitemap_url = queue.popleft()
            canonical = ctx.canonical(sitemap_url)
            if canonical is None or canonical in seen:
                continue
            if len(seen) >= config.max_sitemaps:
                ctx.note("sitemap", canonical, "sitemap_limit_reached")
                return False
            seen.add(canonical)
            ctx.take_page()
            try:
                result = ctx.fetcher.fetch(
                    canonical,
                    domains=ctx.domains,
                    kind="sitemap",
                    max_bytes=ctx.limits.max_sitemap_bytes,
                )
            except FetchError as exc:
                if not is_recoverable(exc):
                    raise
                complete = False
                continue
            data = result.body
            if data[:2] == b"\x1f\x8b":
                data = bounded_gunzip(data, ctx.limits.max_sitemap_bytes)
            try:
                sitemap = parse_sitemap(data, max_entries=SITEMAP_PROTOCOL_MAX_URLS)
            except XmlParseError as exc:
                ctx.fetcher.record(
                    "parse", "failed", canonical, error_code=exc.code, detail=str(exc)
                )
                complete = False
                continue
            complete = complete and not sitemap.truncated
            if sitemap.is_index:
                queue.extend(entry.url for entry in sitemap.entries)
                continue
            emitted = self._emit_entries(ctx, config, sitemap, canonical, emitted)
            if emitted < 0:
                return False
        return complete

    @staticmethod
    def _emit_entries(
        ctx: AdapterContext, config: SitemapConfig, sitemap: Sitemap, sitemap_url: str, emitted: int
    ) -> int:
        """Emit matching URLs; returns the new count, or -1 when max_urls stopped it."""
        for entry in sitemap.entries:
            url = ctx.canonical(entry.url)
            if url is None:
                continue
            path = urlsplit(url).path
            if config.include_paths and not path_matches(path, config.include_paths):
                continue
            if path_matches(path, config.exclude_paths):
                continue
            if emitted >= config.max_urls:
                ctx.note("sitemap", sitemap_url, "max_urls_reached")
                return -1
            # Sitemap URLs are listed, not fetched: no HTTP metadata is known.
            ctx.emit(
                DiscoveredItem(
                    url=entry.url,
                    canonical_url=url,
                    source_slug=ctx.spec.slug,
                    method="sitemap",
                    discovered_at=ctx.now(),
                    modified_date=parse_date(entry.lastmod),
                )
            )
            emitted += 1
        return emitted


class FeedAdapter:
    method: ClassVar[MethodName] = "feed"
    api_domains: ClassVar[tuple[str, ...]] = ()

    def discover(self, ctx: AdapterContext, config: FeedConfig) -> bool:
        complete = True
        for feed_url in config.urls:
            canonical = ctx.canonical(feed_url)
            if canonical is None:
                ctx.note("feed", feed_url, "outside_approved_domains")
                complete = False
                continue
            ctx.take_page()
            try:
                result = ctx.fetcher.fetch(canonical, domains=ctx.domains, kind="feed")
            except FetchError as exc:
                if not is_recoverable(exc):
                    raise
                complete = False
                continue
            try:
                feed = parse_feed(result.body, max_entries=config.max_items)
            except XmlParseError as exc:
                ctx.fetcher.record(
                    "parse", "failed", canonical, error_code=exc.code, detail=str(exc)
                )
                complete = False
                continue
            complete = complete and not feed.truncated
            for entry in feed.entries:
                url = ctx.canonical(entry.url)
                if url is None:
                    # Feeds may link elsewhere; only approved domains are recorded.
                    continue
                ctx.emit(
                    DiscoveredItem(
                        url=entry.url,
                        canonical_url=url,
                        source_slug=ctx.spec.slug,
                        method="feed",
                        discovered_at=ctx.now(),
                        title=entry.title,
                        description=entry.summary,
                        publication_date=parse_date(entry.published),
                    )
                )
        return complete


class HtmlLinksAdapter:
    """Breadth-first, same-domain, include-pattern-bounded link discovery."""

    method: ClassVar[MethodName] = "html_links"
    api_domains: ClassVar[tuple[str, ...]] = ()

    def discover(self, ctx: AdapterContext, config: HtmlLinksConfig) -> bool:
        queue: deque[tuple[str, int]] = deque()
        queued: set[str] = set()
        for start in config.start_urls:
            canonical = ctx.canonical(start)
            if canonical and canonical not in queued:
                queue.append((canonical, 0))
                queued.add(canonical)
        pages = 0
        complete = True
        extensions = tuple(e.lower() for e in config.document_extensions)
        while queue:
            url, depth = queue.popleft()
            if pages >= config.max_pages:
                ctx.note("html_links", url, "max_pages_reached")
                return False
            ctx.take_page()
            pages += 1
            try:
                result = ctx.fetcher.fetch(
                    url, domains=ctx.domains, kind="page", conditional=ctx.conditional_for(url)
                )
            except FetchError as exc:
                if not is_recoverable(exc):
                    raise
                complete = False
                continue
            if result.not_modified:
                continue
            meta = parse_html(result.text(), result.final_url)
            path = urlsplit(url).path
            if not meta.noindex and path_matches(path, config.include_paths):
                ctx.emit(
                    DiscoveredItem(
                        url=url,
                        canonical_url=url,
                        source_slug=ctx.spec.slug,
                        method="html_links",
                        discovered_at=ctx.now(),
                        title=meta.title,
                        description=meta.description,
                        language_hint=meta.language,
                        publication_date=parse_date(meta.published),
                        http=_http(result),
                    )
                )
            if meta.nofollow:
                continue
            complete = complete and not meta.links_truncated
            self._follow_links(
                ctx,
                config,
                meta.links,
                depth=depth,
                queue=queue,
                queued=queued,
                extensions=extensions,
            )
        return complete

    @staticmethod
    def _follow_links(
        ctx: AdapterContext,
        config: HtmlLinksConfig,
        links: Iterable[PageLink],
        *,
        depth: int,
        queue: deque[tuple[str, int]],
        queued: set[str],
        extensions: tuple[str, ...],
    ) -> None:
        for link in links:
            target = ctx.canonical(link.url)
            if target is None or target in queued:
                continue
            link_path = urlsplit(target).path
            if not path_matches(link_path, config.include_paths) or path_matches(
                link_path, config.exclude_paths
            ):
                continue
            queued.add(target)
            is_document = PurePosixPath(link_path).suffix.lower() in extensions
            if not is_document and depth < config.max_depth:
                queue.append((target, depth + 1))
                continue
            # A document link, or a page beyond the depth limit: record the link's
            # metadata only. Documents are never downloaded during discovery.
            ctx.emit(
                DiscoveredItem(
                    url=link.url,
                    canonical_url=target,
                    source_slug=ctx.spec.slug,
                    method="html_links",
                    discovered_at=ctx.now(),
                    title=link.text,
                )
            )
