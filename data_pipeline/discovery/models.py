"""Result types of discovery. Plain frozen dataclasses: no I/O, no ORM."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

# Values mirror app.models.enums.DiscoveryMethod (checked by a test).
MethodName = Literal[
    "direct_url",
    "sitemap",
    "feed",
    "html_links",
    "github_repository",
    "huggingface_dataset",
    "manual",
    "structured_import",
]
# Values mirror app.models.enums.CrawlPolicy.
CrawlPolicyName = Literal["none", "api_only", "feeds_and_sitemaps", "bounded_links"]
# Values mirror app.models.enums.EventOutcome.
Outcome = Literal["succeeded", "not_modified", "failed", "blocked", "skipped"]
ConfidenceName = Literal["none", "low", "medium", "high"]

POLICY_ORDER: dict[CrawlPolicyName, int] = {
    "none": 0,
    "api_only": 1,
    "feeds_and_sitemaps": 2,
    "bounded_links": 3,
}

MAX_TITLE_LENGTH = 500
MAX_DESCRIPTION_LENGTH = 1000
MAX_KEYWORDS = 20


@dataclass(frozen=True, slots=True)
class HttpMetadata:
    status: int | None
    final_url: str | None
    etag: str | None = None
    last_modified: str | None = None
    content_type: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredItem:
    """One candidate resource found by an adapter. Unknown fields stay ``None``."""

    url: str
    canonical_url: str
    source_slug: str
    method: MethodName
    discovered_at: datetime
    title: str | None = None
    description: str | None = None
    resource_type_hint: str | None = None
    language_hint: str | None = None
    publication_date: date | None = None
    # Last-modification date the source itself declares (sitemap lastmod).
    modified_date: date | None = None
    http: HttpMetadata | None = None
    external_id: str | None = None
    declared_license: str | None = None
    keywords: tuple[str, ...] = ()
    access_note: str | None = None


@dataclass(frozen=True, slots=True)
class Label:
    value: str
    confidence: ConfidenceName
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Classification:
    """Deterministic classification with its evidence. Lists are best first."""

    classifier: str
    resource_type: Label
    language: Label
    exams: tuple[Label, ...] = ()
    subjects: tuple[Label, ...] = ()

    @property
    def overall_confidence(self) -> ConfidenceName:
        return self.resource_type.confidence


@dataclass(frozen=True, slots=True)
class ClassifiedItem:
    item: DiscoveredItem
    classification: Classification


@dataclass(frozen=True, slots=True)
class DiscoveryEvent:
    """Audit record of one network decision (request, block, skip, parse error)."""

    action: str
    outcome: Outcome
    url: str | None = None
    http_status: int | None = None
    error_code: str | None = None
    detail: str | None = None
    at: datetime | None = None


@dataclass(slots=True)
class MethodResult:
    method: MethodName
    items: int = 0
    complete: bool = False
    error_code: str | None = None
    error: str | None = None


@dataclass(slots=True)
class DiscoveryReport:
    source_slug: str
    started_at: datetime
    finished_at: datetime | None = None
    items: list[ClassifiedItem] = field(default_factory=list[ClassifiedItem])
    events: list[DiscoveryEvent] = field(default_factory=list[DiscoveryEvent])
    methods: list[MethodResult] = field(default_factory=list[MethodResult])
    requests_made: int = 0
    pages_fetched: int = 0
    duplicates_in_run: int = 0
    cancelled: bool = False
    robots: dict[str, str] = field(default_factory=dict[str, str])
    # Overall robots.txt state for the source (mirrors app.models.enums.RobotsStatus).
    robots_summary: str = "unknown"
    # True for manual registration and file imports: the items are not a full listing
    # of the source, so absence from this report says nothing about removal.
    partial_listing: bool = False

    @property
    def errors(self) -> int:
        return sum(1 for e in self.events if e.outcome in ("failed", "blocked"))

    @property
    def complete(self) -> bool:
        """True when every method finished without hitting a limit or an error."""
        return (
            not self.cancelled
            and bool(self.methods)
            and all(m.complete and m.error_code is None for m in self.methods)
        )

    @property
    def succeeded_methods(self) -> int:
        return sum(1 for m in self.methods if m.error_code is None)
