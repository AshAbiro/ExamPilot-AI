"""Literals duplicated in data_pipeline (no DB dependency) must match the backend enums."""

from __future__ import annotations

from typing import get_args, get_type_hints

from app.models.enums import (
    CrawlPolicy,
    DiscoveryMethod,
    EventOutcome,
    ResourceCategory,
    RobotsStatus,
    SourceCategory,
)
from data_pipeline.classification.rules import CATEGORY_DEFAULT_TYPE, TYPE_RULES
from data_pipeline.discovery.models import CrawlPolicyName, MethodName, Outcome
from data_pipeline.discovery.robots import RobotsPolicy
from data_pipeline.source_registry.models import SourceCategoryLiteral


def test_method_names_match_discovery_method_enum() -> None:
    assert set(get_args(MethodName)) == {m.value for m in DiscoveryMethod}


def test_crawl_policy_names_match() -> None:
    assert set(get_args(CrawlPolicyName)) == {p.value for p in CrawlPolicy}


def test_event_outcomes_match() -> None:
    assert set(get_args(Outcome)) == {o.value for o in EventOutcome}


def test_registry_categories_match() -> None:
    assert set(get_args(SourceCategoryLiteral)) == {c.value for c in SourceCategory}


def test_classifier_resource_types_are_valid_categories() -> None:
    valid = {c.value for c in ResourceCategory}
    labels = {rule.resource_type for rule in TYPE_RULES} | set(CATEGORY_DEFAULT_TYPE.values())
    assert labels - valid == set()


def test_robots_summaries_are_valid() -> None:
    returned = get_type_hints(RobotsPolicy.summary)["return"]
    assert set(get_args(returned)) <= {s.value for s in RobotsStatus}
