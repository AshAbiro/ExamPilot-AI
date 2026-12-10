"""Runs a source's configured adapters with limits and error isolation.

One failing method never stops the others (unless the shared request budget
is exhausted or the run is cancelled). The engine performs no database I/O;
the backend persists its :class:`DiscoveryReport`.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

import httpx

from data_pipeline.acquisition.url_policy import Resolver, default_resolver
from data_pipeline.classification import ClassificationInput, Classifier, RuleBasedClassifier
from data_pipeline.discovery.adapters import (
    DEFAULT_ADAPTERS,
    AdapterContext,
    DiscoveryAdapter,
    ItemCollector,
    KnownResource,
    LimitReachedError,
)
from data_pipeline.discovery.config import (
    DiscoveryLimits,
    MethodConfig,
    SourceSpec,
    method_allowed,
)
from data_pipeline.discovery.http import (
    BudgetExhaustedError,
    CancelledError,
    FetchError,
    SafeFetcher,
    build_discovery_client,
)
from data_pipeline.discovery.models import ClassifiedItem, DiscoveryReport, MethodResult
from data_pipeline.discovery.parsers.api import ApiParseError
from data_pipeline.discovery.parsers.xml import XmlParseError
from data_pipeline.discovery.robots import RobotsPolicy

ClientFactory = Callable[[DiscoveryLimits, Resolver], httpx.Client]

__all__ = ["ClientFactory", "DiscoveryEngine"]


class DiscoveryEngine:
    def __init__(
        self,
        *,
        limits: DiscoveryLimits | None = None,
        client_factory: ClientFactory = build_discovery_client,
        resolver: Resolver = default_resolver,
        classifier: Classifier | None = None,
        adapters: Mapping[str, DiscoveryAdapter] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.limits = limits or DiscoveryLimits()
        self._client_factory = client_factory
        self._resolver = resolver
        self._classifier: Classifier = classifier or RuleBasedClassifier()
        self._adapters = adapters or DEFAULT_ADAPTERS
        self._sleep = sleep
        self._clock = clock
        self._now = now

    def run(
        self,
        spec: SourceSpec,
        *,
        known: Mapping[str, KnownResource] | None = None,
        max_pages: int | None = None,
        is_cancelled: Callable[[], bool] = lambda: False,
    ) -> DiscoveryReport:
        report = DiscoveryReport(source_slug=spec.slug, started_at=self._now())
        reason = _not_configured_reason(spec)
        if reason:
            report.methods.append(
                MethodResult(method="manual", error_code="not_configured", error=reason)
            )
            report.finished_at = self._now()
            return report

        limits = self.limits
        if spec.config.rate_limit_per_minute:
            per_host = max(
                limits.min_seconds_between_requests_per_host, 60 / spec.config.rate_limit_per_minute
            )
        else:
            per_host = limits.min_seconds_between_requests_per_host
        page_budget = min(max_pages or limits.max_pages_per_run, limits.max_pages_per_run)

        client = self._client_factory(limits, self._resolver)
        fetcher = SafeFetcher(
            client=client,
            limits=limits,
            resolver=self._resolver,
            sleep=self._sleep,
            clock=self._clock,
            is_cancelled=is_cancelled,
        )
        assert fetcher.rate_limiter is not None  # noqa: S101 - created in __post_init__
        for domain in spec.approved_domains:
            fetcher.rate_limiter.set_interval(domain, per_host)
        robots = RobotsPolicy(fetcher, spec.approved_domains)
        fetcher.robots_check = robots.check
        collector = ItemCollector(limits.max_items_per_run)
        context = AdapterContext(
            spec=spec,
            fetcher=fetcher,
            robots=robots,
            limits=limits,
            collector=collector,
            now=self._now,
            max_pages=page_budget,
            known=known or {},
        )
        try:
            for config in spec.config.methods:
                result = MethodResult(method=config.type)
                report.methods.append(result)
                if not self._run_method(context, config, result, report):
                    break
        finally:
            client.close()

        for item in collector.items.values():
            data = ClassificationInput.from_item(
                item,
                source_category=spec.category,
                source_exam_codes=spec.exam_codes,
                source_subject_codes=spec.subject_codes,
            )
            report.items.append(ClassifiedItem(item, self._classifier.classify(data)))
        report.events = list(fetcher.events)
        report.requests_made = fetcher.requests_made
        report.pages_fetched = context.pages_fetched
        report.duplicates_in_run = collector.duplicates
        report.robots = robots.states
        report.robots_summary = robots.summary()
        report.finished_at = self._now()
        return report

    def _run_method(
        self,
        context: AdapterContext,
        config: MethodConfig,
        result: MethodResult,
        report: DiscoveryReport,
    ) -> bool:
        """Run one configured method; return False when the whole run must stop."""
        spec, fetcher, collector = context.spec, context.fetcher, context.collector
        if not method_allowed(spec.crawl_policy, config):
            result.error_code = "method_not_permitted"
            result.error = f"crawl policy '{spec.crawl_policy}' does not permit '{config.type}'"
            fetcher.record(
                "method", "skipped", None, error_code=result.error_code, detail=result.error
            )
            return True
        adapter = self._adapters.get(config.type)
        if adapter is None:
            result.error_code = "adapter_unavailable"
            return True
        before = len(collector.items)
        keep_going = True
        try:
            result.complete = adapter.discover(context, config)
        except (BudgetExhaustedError, CancelledError) as exc:
            result.error_code = exc.code
            result.error = str(exc)
            report.cancelled = isinstance(exc, CancelledError)
            fetcher.record("method", "skipped", None, error_code=exc.code, detail=str(exc))
            keep_going = False
        except LimitReachedError as exc:
            result.complete = False
            fetcher.record("method", "skipped", None, error_code=exc.code, detail=str(exc))
        except FetchError as exc:
            result.error_code = exc.code
            result.error = str(exc)
        except (XmlParseError, ApiParseError) as exc:
            result.error_code = "parse_error"
            result.error = str(exc)
            fetcher.record("parse", "failed", None, error_code="parse_error", detail=str(exc))
        result.items = len(collector.items) - before
        return keep_going


def _not_configured_reason(spec: SourceSpec) -> str | None:
    if spec.crawl_policy == "none":
        return "crawl policy is 'none'"
    if not spec.config.methods:
        return "no discovery methods configured"
    if not spec.approved_domains:
        return "no approved domains"
    return None
