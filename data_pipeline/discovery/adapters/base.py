"""Adapter interface and the per-run context adapters work with.

To add a discovery method, see docs/SOURCE_ADAPTER_GUIDE.md: write a config
model in ``config.py`` (with its minimum crawl policy), an adapter class here
implementing :class:`DiscoveryAdapter`, register it in ``adapters/__init__``,
and add the method name to the enums and tests.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar, Protocol
from urllib.parse import urlsplit

from data_pipeline.acquisition.url_policy import UrlPolicyError, host_in_domains, normalize_url
from data_pipeline.discovery.config import DiscoveryLimits, SourceSpec
from data_pipeline.discovery.http import (
    BudgetExhaustedError,
    CancelledError,
    FetchError,
    SafeFetcher,
)
from data_pipeline.discovery.models import DiscoveredItem, MethodName
from data_pipeline.discovery.robots import RobotsPolicy


class LimitReachedError(FetchError):
    """A per-run limit stopped a method early. Not a failure, but not complete."""


def is_recoverable(exc: FetchError) -> bool:
    """Whether an adapter may skip this URL and carry on with the next one.

    Run-level stops (budget, cancellation, limits) and rate limiting are not.
    """
    if isinstance(exc, (BudgetExhaustedError, CancelledError, LimitReachedError)):
        return False
    return exc.http_status != 429


@dataclass(frozen=True, slots=True)
class KnownResource:
    """What we already know about a URL, for conditional requests."""

    etag: str | None
    last_modified: str | None


class ItemCollector:
    """De-duplicates items within a run by canonical URL and external id."""

    def __init__(self, max_items: int) -> None:
        self.max_items = max_items
        self.items: dict[str, DiscoveredItem] = {}
        self._external: dict[str, str] = {}
        self.duplicates = 0

    def add(self, item: DiscoveredItem) -> bool:
        """Add or enrich an item. Returns True if it was new."""
        key = item.canonical_url
        if item.external_id and item.external_id in self._external:
            key = self._external[item.external_id]
        existing = self.items.get(key)
        if existing is not None:
            self.duplicates += 1
            # Keep the richer observation (one that was actually fetched wins).
            if item.http is not None and existing.http is None:
                self.items[key] = item
            return False
        if len(self.items) >= self.max_items:
            raise LimitReachedError("item_limit_reached", "per-run item limit reached")
        self.items[key] = item
        if item.external_id:
            self._external[item.external_id] = key
        return True


@dataclass(slots=True)
class AdapterContext:
    spec: SourceSpec
    fetcher: SafeFetcher
    robots: RobotsPolicy
    limits: DiscoveryLimits
    collector: ItemCollector
    now: Callable[[], datetime]
    max_pages: int
    known: Mapping[str, KnownResource] = field(default_factory=dict[str, KnownResource])
    pages_fetched: int = 0

    @property
    def domains(self) -> tuple[str, ...]:
        return self.spec.approved_domains

    def take_page(self) -> None:
        if self.pages_fetched >= self.max_pages:
            raise LimitReachedError("page_limit_reached", "per-run page limit reached")
        self.pages_fetched += 1

    def canonical(self, url: str) -> str | None:
        """Canonical URL if it is HTTPS and inside the approved domains, else None."""
        try:
            canonical = normalize_url(url)
        except UrlPolicyError:
            return None
        parts = urlsplit(canonical)
        if parts.scheme != "https" or not host_in_domains(parts.hostname or "", self.domains):
            return None
        return canonical

    def emit(self, item: DiscoveredItem) -> bool:
        return self.collector.add(item)

    def conditional_for(self, canonical_url: str) -> tuple[str | None, str | None] | None:
        known = self.known.get(canonical_url)
        if known is None or (known.etag is None and known.last_modified is None):
            return None
        return (known.etag, known.last_modified)

    def note(self, action: str, url: str | None, code: str, detail: str | None = None) -> None:
        self.fetcher.record(action, "skipped", url, error_code=code, detail=detail)


class DiscoveryAdapter(Protocol):
    """One discovery method. ``discover`` returns True when it enumerated
    everything its configuration describes (no limit or error cut it short)."""

    method: ClassVar[MethodName]
    # Fixed API hosts this adapter may call in addition to the source's domains.
    api_domains: ClassVar[tuple[str, ...]]

    def discover(self, ctx: AdapterContext, config: Any) -> bool: ...
