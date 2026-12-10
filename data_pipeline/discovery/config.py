"""Per-source discovery configuration (stored in the registry) and run limits.

Configuration is validated strictly. Every method is bounded by explicit
limits, and link discovery needs include patterns, so no configuration can
describe an unbounded or arbitrary-site crawl.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from data_pipeline.discovery.models import POLICY_ORDER, CrawlPolicyName, MethodName

_HTTPS_URL = r"^https://[^\s]+$"
_GITHUB_REPO = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$"
_HF_DATASET = r"^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,95}/)?[A-Za-z0-9][A-Za-z0-9._-]{0,95}$"

DEFAULT_USER_AGENT = (
    "ExamPilotAI-DiscoveryBot/0.2 (educational resource metadata discovery; respects robots.txt)"
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _check_globs(patterns: list[str]) -> list[str]:
    for pattern in patterns:
        if not pattern.startswith(("/", "*")):
            raise ValueError(f"path pattern must start with '/' or '*': {pattern!r}")
        if len(pattern) > 200 or pattern.count("*") > 4:
            raise ValueError(f"path pattern too complex: {pattern!r}")
    return patterns


class _MethodConfig(_Strict):
    """Base: subclasses declare the minimum crawl policy they need."""

    minimum_policy: ClassVar[CrawlPolicyName] = "bounded_links"


class DirectUrlsConfig(_MethodConfig):
    """Check a fixed list of known resource URLs (metadata via HEAD/GET)."""

    minimum_policy: ClassVar[CrawlPolicyName] = "feeds_and_sitemaps"
    type: Literal["direct_url"]
    urls: list[Annotated[str, Field(pattern=_HTTPS_URL, max_length=2000)]] = Field(
        min_length=1, max_length=200
    )


class SitemapConfig(_MethodConfig):
    minimum_policy: ClassVar[CrawlPolicyName] = "feeds_and_sitemaps"
    type: Literal["sitemap"]
    urls: list[Annotated[str, Field(pattern=_HTTPS_URL, max_length=2000)]] = Field(
        min_length=1, max_length=10
    )
    include_paths: list[str] = Field(default_factory=list[str], max_length=20)
    exclude_paths: list[str] = Field(default_factory=list[str], max_length=20)
    max_urls: int = Field(default=500, ge=1, le=5000)
    max_sitemaps: int = Field(default=5, ge=1, le=20)

    check_paths = field_validator("include_paths", "exclude_paths")(_check_globs)


class FeedConfig(_MethodConfig):
    minimum_policy: ClassVar[CrawlPolicyName] = "feeds_and_sitemaps"
    type: Literal["feed"]
    urls: list[Annotated[str, Field(pattern=_HTTPS_URL, max_length=2000)]] = Field(
        min_length=1, max_length=10
    )
    max_items: int = Field(default=200, ge=1, le=1000)


class HtmlLinksConfig(_MethodConfig):
    """Bounded same-site link discovery from listed start pages.

    Only links whose path matches ``include_paths`` are reported or followed,
    so the crawl can never wander across a site, let alone the web.
    """

    minimum_policy: ClassVar[CrawlPolicyName] = "bounded_links"
    type: Literal["html_links"]
    start_urls: list[Annotated[str, Field(pattern=_HTTPS_URL, max_length=2000)]] = Field(
        min_length=1, max_length=10
    )
    include_paths: list[str] = Field(min_length=1, max_length=20)
    exclude_paths: list[str] = Field(default_factory=list[str], max_length=20)
    max_depth: int = Field(default=1, ge=0, le=2)
    max_pages: int = Field(default=10, ge=1, le=50)
    # Report links to documents (PDF etc.) without fetching them.
    document_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".zip"],
        max_length=20,
    )

    check_paths = field_validator("include_paths", "exclude_paths")(_check_globs)


class GithubRepositoryConfig(_MethodConfig):
    minimum_policy: ClassVar[CrawlPolicyName] = "api_only"
    type: Literal["github_repository"]
    repos: list[Annotated[str, Field(pattern=_GITHUB_REPO)]] = Field(min_length=1, max_length=50)


class HuggingFaceDatasetConfig(_MethodConfig):
    minimum_policy: ClassVar[CrawlPolicyName] = "api_only"
    type: Literal["huggingface_dataset"]
    datasets: list[Annotated[str, Field(pattern=_HF_DATASET)]] = Field(min_length=1, max_length=50)


MethodConfig = Annotated[
    DirectUrlsConfig
    | SitemapConfig
    | FeedConfig
    | HtmlLinksConfig
    | GithubRepositoryConfig
    | HuggingFaceDatasetConfig,
    Field(discriminator="type"),
]


class SourceDiscoveryConfig(_Strict):
    methods: list[MethodConfig] = Field(default_factory=list[MethodConfig], max_length=10)
    # Optional stricter per-source rate (requests per minute to each host).
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=30)


def method_allowed(policy: CrawlPolicyName, method: MethodConfig) -> bool:
    return POLICY_ORDER[policy] >= POLICY_ORDER[method.minimum_policy] and policy != "none"


def method_name(method: MethodConfig) -> MethodName:
    return method.type


def path_matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def validate_domain(domain: str) -> str:
    value = domain.strip().lower().rstrip(".")
    if not _DOMAIN.fullmatch(value):
        raise ValueError(f"invalid domain name: {domain!r}")
    return value


@dataclass(frozen=True, slots=True)
class DiscoveryLimits:
    """Hard bounds for one discovery run. Defaults are deliberately small."""

    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 15.0
    max_response_bytes: int = 2 * 1024 * 1024
    max_sitemap_bytes: int = 10 * 1024 * 1024
    max_redirects: int = 3
    min_seconds_between_requests_per_host: float = 2.0
    max_requests_per_run: int = 60
    max_pages_per_run: int = 50
    max_items_per_run: int = 2000
    max_attempts: int = 3
    backoff_base_seconds: float = 2.0
    backoff_max_seconds: float = 30.0
    max_retry_after_seconds: float = 120.0
    max_crawl_delay_seconds: float = 30.0
    user_agent: str = DEFAULT_USER_AGENT

    def __post_init__(self) -> None:
        checks = {
            "connect timeout must be in (0, 30]": 0 < self.connect_timeout_seconds <= 30,
            "read timeout must be in (0, 120]": 0 < self.read_timeout_seconds <= 120,
            "max_response_bytes must be in (0, 20 MiB]": 0
            < self.max_response_bytes
            <= 20 * 1024 * 1024,
            "max_sitemap_bytes must be in (0, 50 MiB]": 0
            < self.max_sitemap_bytes
            <= 50 * 1024 * 1024,
            "max_redirects must be in [0, 5]": 0 <= self.max_redirects <= 5,
            "politeness delay must be at least 1 second per host": (
                self.min_seconds_between_requests_per_host >= 1.0
            ),
            "max_requests_per_run must be in [1, 1000]": 1 <= self.max_requests_per_run <= 1000,
            "max_pages_per_run must be in [1, 1000]": 1 <= self.max_pages_per_run <= 1000,
            "max_items_per_run must be in [1, 20000]": 1 <= self.max_items_per_run <= 20000,
            "max_attempts must be in [1, 5]": 1 <= self.max_attempts <= 5,
            "backoff must be non-negative and ordered": (
                0 <= self.backoff_base_seconds <= self.backoff_max_seconds
            ),
            "max_retry_after_seconds must be in [0, 600]": (
                0 <= self.max_retry_after_seconds <= 600
            ),
            "user agent must identify the bot": "ExamPilotAI" in self.user_agent,
        }
        problems = [message for message, ok in checks.items() if not ok]
        if problems:
            raise ValueError("; ".join(problems))

    def backoff(self, attempt: int) -> float:
        """Delay after the given failed 1-based attempt (exponential, capped)."""
        return min(self.backoff_max_seconds, self.backoff_base_seconds * (2 ** (attempt - 1)))


@dataclass(frozen=True, slots=True)
class SourceSpec:
    """What the engine needs to know about one source."""

    slug: str
    crawl_policy: CrawlPolicyName
    approved_domains: tuple[str, ...]
    config: SourceDiscoveryConfig
    category: str = "other"
    exam_codes: tuple[str, ...] = ()
    subject_codes: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
