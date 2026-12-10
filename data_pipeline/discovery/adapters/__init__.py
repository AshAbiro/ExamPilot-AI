"""Registry of discovery adapters, keyed by method name."""

from __future__ import annotations

from collections.abc import Mapping

from data_pipeline.discovery.adapters.apis import GithubRepositoryAdapter, HuggingFaceDatasetAdapter
from data_pipeline.discovery.adapters.base import (
    AdapterContext,
    DiscoveryAdapter,
    ItemCollector,
    KnownResource,
    LimitReachedError,
)
from data_pipeline.discovery.adapters.web import (
    DirectUrlAdapter,
    FeedAdapter,
    HtmlLinksAdapter,
    SitemapAdapter,
)
from data_pipeline.discovery.models import MethodName

DEFAULT_ADAPTERS: Mapping[MethodName, DiscoveryAdapter] = {
    "direct_url": DirectUrlAdapter(),
    "sitemap": SitemapAdapter(),
    "feed": FeedAdapter(),
    "html_links": HtmlLinksAdapter(),
    "github_repository": GithubRepositoryAdapter(),
    "huggingface_dataset": HuggingFaceDatasetAdapter(),
}

__all__ = [
    "DEFAULT_ADAPTERS",
    "AdapterContext",
    "DiscoveryAdapter",
    "ItemCollector",
    "KnownResource",
    "LimitReachedError",
]
