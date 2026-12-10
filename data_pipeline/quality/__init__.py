"""Transparent source quality indicators.

Each dimension is reported separately as a level with the reasons behind it.
There is deliberately no combined score: a single number would suggest a
precision the inputs do not have, and none of these indicators says anything
about whether reuse of the source's content is permitted.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

Level = Literal["high", "medium", "low", "unknown"]


_AVAILABILITY: dict[str, Level] = {
    "reachable": "high",
    "redirected": "medium",
    "unreachable": "low",
    "blocked_by_policy": "unknown",
}


@dataclass(frozen=True, slots=True)
class QualityRules:
    """Configurable thresholds. Changing them changes the reported levels only."""

    authority_levels: dict[str, Level] = field(
        default_factory=lambda: {
            "official_exam_body": "high",
            "government": "high",
            "academic_institution": "high",
            "international_organization": "high",
            "research_publisher": "medium",
            "open_community": "medium",
            "news_agency": "medium",
            "commercial": "low",
            "unknown": "unknown",
        }
    )
    recent_check_days: int = 30
    stale_check_days: int = 90
    min_checks_for_reliability: int = 3
    reliable_success_share: float = 0.9
    unreliable_success_share: float = 0.5


@dataclass(frozen=True, slots=True)
class Indicator:
    dimension: str
    level: Level
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SourceFacts:
    authority_level: str
    exam_codes: Collection[str]
    category: str
    filled_fields: Collection[str]
    expected_fields: Collection[str]
    link_check_status: str
    last_successful_check_at: datetime | None
    total_checks: int
    successful_checks: int
    license_verification_status: str
    has_terms_url: bool
    has_licensing_url: bool
    review_status: str


def assess_source(
    facts: SourceFacts, rules: QualityRules | None = None, now: datetime | None = None
) -> list[Indicator]:
    rules = rules or QualityRules()
    now = now or datetime.now(UTC)
    out: list[Indicator] = []

    level = rules.authority_levels.get(facts.authority_level, "unknown")
    out.append(Indicator("authority", level, (f"publisher type: {facts.authority_level}",)))

    if facts.exam_codes:
        out.append(
            Indicator("relevance", "high", (f"covers {len(facts.exam_codes)} tracked exam(s)",))
        )
    elif facts.category in ("open_educational_resource", "research_dataset"):
        out.append(Indicator("relevance", "medium", ("general educational material",)))
    else:
        out.append(Indicator("relevance", "low", ("no tracked exam linked",)))

    filled = len(set(facts.filled_fields) & set(facts.expected_fields))
    total = len(set(facts.expected_fields))
    share = filled / total if total else 0.0
    completeness: Level = "high" if share >= 0.8 else "medium" if share >= 0.5 else "low"
    out.append(
        Indicator("metadata_completeness", completeness, (f"{filled} of {total} fields recorded",))
    )

    availability = _AVAILABILITY.get(facts.link_check_status, "unknown")
    out.append(
        Indicator("availability", availability, (f"last link check: {facts.link_check_status}",))
    )

    if facts.last_successful_check_at is None:
        out.append(Indicator("check_recency", "unknown", ("never checked successfully",)))
    else:
        age = now - facts.last_successful_check_at
        recency: Level = (
            "high"
            if age <= timedelta(days=rules.recent_check_days)
            else "medium"
            if age <= timedelta(days=rules.stale_check_days)
            else "low"
        )
        out.append(
            Indicator("check_recency", recency, (f"last successful check {age.days} days ago",))
        )

    if facts.total_checks < rules.min_checks_for_reliability:
        out.append(
            Indicator(
                "reliability",
                "unknown",
                (f"only {facts.total_checks} check(s) recorded; not enough history",),
            )
        )
    else:
        success = facts.successful_checks / facts.total_checks
        reliability: Level = (
            "high"
            if success >= rules.reliable_success_share
            else "low"
            if success < rules.unreliable_success_share
            else "medium"
        )
        out.append(
            Indicator(
                "reliability",
                reliability,
                (f"{facts.successful_checks} of {facts.total_checks} checks succeeded",),
            )
        )

    if facts.license_verification_status == "verified":
        out.append(Indicator("licensing_clarity", "high", ("licence verified by a reviewer",)))
    elif facts.has_terms_url or facts.has_licensing_url:
        out.append(
            Indicator(
                "licensing_clarity", "medium", ("terms or licence page recorded, not verified",)
            )
        )
    else:
        out.append(Indicator("licensing_clarity", "low", ("no terms or licence information",)))

    verified: Level = "high" if facts.review_status == "approved" else "unknown"
    out.append(Indicator("verification", verified, (f"review status: {facts.review_status}",)))
    return out
