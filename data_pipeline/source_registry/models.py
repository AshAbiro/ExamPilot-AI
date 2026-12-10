"""Schema for ``sources.yaml``. Validation is strict: unknown keys are errors.

Schema version 2 (Phase 1.2) adds classification, discovery configuration and
URL-verification fields. Version 1 files still validate: every new field is
optional and defaults to the safest value (no crawling, unknown authority).

Nothing in this file can grant rights or enable discovery. Rights fields are
set only by authorised reviewers in the database, and ``discovery_enabled`` is
never imported from the registry.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from data_pipeline.acquisition.url_policy import host_in_domains
from data_pipeline.discovery.config import SourceDiscoveryConfig, method_allowed, validate_domain
from data_pipeline.discovery.models import CrawlPolicyName

SourceTypeLiteral = Literal[
    "official_exam_provider",
    "educational_institution",
    "government_organization",
    "research_dataset_repository",
    "open_educational_resource",
    "commercial_educational_provider",
    "other",
]
# Values mirror app.models.enums.SourceCategory / SourceAuthority / DiscoveryFrequency.
SourceCategoryLiteral = Literal[
    "english_proficiency",
    "university_admission",
    "national_academic",
    "government_employment",
    "international_exam",
    "professional_exam",
    "open_educational_resource",
    "research_dataset",
    "current_affairs",
    "commercial_platform",
    "other",
]
AuthorityLiteral = Literal[
    "official_exam_body",
    "government",
    "academic_institution",
    "international_organization",
    "research_publisher",
    "open_community",
    "news_agency",
    "commercial",
    "unknown",
]
FrequencyLiteral = Literal["manual", "daily", "weekly", "monthly"]
# Outcome of the most recent manual or automated URL verification of base_url.
UrlStatusLiteral = Literal[
    "unverified", "reachable", "redirected", "unreachable", "blocked_by_policy", "not_found"
]
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_GEO = re.compile(r"^([A-Z]{2}|global|south-asia)$")


class UrlVerification(BaseModel):
    """What a person or the link checker actually observed. Never inferred."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: UrlStatusLiteral = "unverified"
    checked_on: date | None = None
    final_url: str | None = Field(default=None, pattern=r"^https?://", max_length=1000)
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _checked_needs_date(self) -> UrlVerification:
        if self.status != "unverified" and self.checked_on is None:
            raise ValueError("a verified URL status needs checked_on")
        return self


class SourceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=200)
    organization: str = Field(min_length=2, max_length=300)
    base_url: str = Field(pattern=r"^https://", max_length=500)
    source_type: SourceTypeLiteral
    is_potential_licensing_partner: bool = False
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    languages: list[str] = Field(default_factory=list[str])
    terms_url: str | None = Field(default=None, pattern=r"^https://")
    licensing_notes: str = Field(min_length=1)
    notes: str | None = None

    # ---- schema version 2 -------------------------------------------------------
    category: SourceCategoryLiteral = "other"
    authority: AuthorityLiteral = "unknown"
    exam_codes: list[str] = Field(default_factory=list[str], max_length=40)
    subject_codes: list[str] = Field(default_factory=list[str], max_length=40)
    geographic_relevance: list[str] = Field(default_factory=list[str], max_length=20)
    description: str | None = Field(default=None, max_length=2000)
    licensing_url: str | None = Field(default=None, pattern=r"^https://")
    approved_domains: list[str] = Field(default_factory=list[str], max_length=10)
    crawl_policy: CrawlPolicyName = "none"
    discovery_frequency: FrequencyLiteral = "manual"
    discovery: SourceDiscoveryConfig | None = None
    url_verification: UrlVerification = Field(default_factory=UrlVerification)

    @field_validator("slug")
    @classmethod
    def _slug_format(cls, value: str) -> str:
        if not _SLUG.fullmatch(value):
            raise ValueError("slug must be lowercase words separated by hyphens")
        return value

    @field_validator("languages")
    @classmethod
    def _language_codes(cls, value: list[str]) -> list[str]:
        for code in value:
            if not re.fullmatch(r"[a-z]{2,3}", code):
                raise ValueError(f"invalid ISO 639 language code: {code!r}")
        return value

    @field_validator("geographic_relevance")
    @classmethod
    def _geo_codes(cls, value: list[str]) -> list[str]:
        for code in value:
            if not _GEO.fullmatch(code):
                raise ValueError(f"invalid geographic code: {code!r} (ISO 3166 alpha-2 or global)")
        return value

    @field_validator("approved_domains")
    @classmethod
    def _domains(cls, value: list[str]) -> list[str]:
        return [validate_domain(d) for d in value]

    @model_validator(mode="after")
    def _discovery_is_consistent(self) -> SourceEntry:
        methods = self.discovery.methods if self.discovery else []
        if self.category == "commercial_platform" and (methods or self.crawl_policy != "none"):
            raise ValueError("commercial platforms are never crawled: crawl_policy must be 'none'")
        if methods and self.crawl_policy == "none":
            raise ValueError("discovery methods are configured but crawl_policy is 'none'")
        if self.crawl_policy != "none" and not self.approved_domains:
            raise ValueError("a crawl policy needs approved_domains")
        for method in methods:
            if not method_allowed(self.crawl_policy, method):
                raise ValueError(
                    f"crawl_policy '{self.crawl_policy}' does not permit method '{method.type}'"
                )
            urls: list[str] = [
                *getattr(method, "urls", ()),
                *getattr(method, "start_urls", ()),
            ]
            for url in urls:
                host = urlsplit(url).hostname or ""
                if not host_in_domains(host, self.approved_domains):
                    raise ValueError(f"{method.type} URL {url} is outside approved_domains")
        return self


class SourceRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1, 2]
    # Registry entries are candidates; none is approved for acquisition here.
    sources: list[SourceEntry] = Field(min_length=1)
