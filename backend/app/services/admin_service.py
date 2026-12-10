"""Read models for the administrative API: listings, details, quality and statistics."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import Select, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.errors import NotFoundError
from app.models.discovery import (
    ChangeEvent,
    DiscoveryEvent,
    DiscoveryJob,
    DiscoveryRun,
    ResourceClassification,
    ResourceSnapshot,
)
from app.models.enums import (
    ChangeStatus,
    CrawlPolicy,
    JobStatus,
    ResourceCategory,
    ReviewStatus,
    RunStatus,
    SourceCategory,
)
from app.models.resource import ResourceRecord, Source
from app.repositories.resource_repository import like_pattern
from app.schemas.admin import (
    AdminResource,
    AdminResourceDetail,
    AdminSource,
    AdminSourceDetail,
    ChangeOut,
    ClassificationOut,
    DiscoveryStats,
    EventOut,
    JobOut,
    QualityIndicatorOut,
    QualityReport,
    RunDetail,
    RunOut,
)
from app.schemas.common import Page, PageParams
from app.services.resource_policy import PUBLIC_DISPLAY_PERMISSIONS, PUBLIC_VISIBLE_STATUSES
from data_pipeline.quality import SourceFacts, assess_source

MAX_RUN_EVENTS: Final = 500
_QUALITY_FIELDS: Final = (
    "description",
    "terms_url",
    "licensing_url",
    "exam_codes",
    "subject_codes",
    "languages",
    "country",
    "approved_domains",
)


def _page[T](session: Session, stmt: Select[T], params: PageParams) -> tuple[list[T], int]:
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(session.scalars(stmt.offset(params.offset).limit(params.page_size)).all())
    return rows, total


def get_source(session: Session, slug: str) -> Source:
    source = session.scalars(select(Source).where(Source.slug == slug)).one_or_none()
    if source is None:
        raise NotFoundError(f"Source '{slug}' was not found.")
    return source


def get_resource(session: Session, resource_id: uuid.UUID) -> ResourceRecord:
    record = session.get(ResourceRecord, resource_id)
    if record is None:
        raise NotFoundError("Resource was not found.")
    return record


# ------------------------------------------------------------------ sources
def list_sources(
    session: Session,
    params: PageParams,
    *,
    category: SourceCategory | None = None,
    discovery_enabled: bool | None = None,
    configured: bool | None = None,
    query: str | None = None,
) -> Page[AdminSource]:
    stmt = select(Source)
    if category is not None:
        stmt = stmt.where(Source.category == category)
    if discovery_enabled is not None:
        stmt = stmt.where(Source.discovery_enabled.is_(discovery_enabled))
    if configured is not None:
        stmt = stmt.where(
            Source.crawl_policy != CrawlPolicy.NONE
            if configured
            else Source.crawl_policy == CrawlPolicy.NONE
        )
    if query:
        pattern = like_pattern(query)
        stmt = stmt.where(
            Source.name.ilike(pattern, escape="\\")
            | Source.slug.ilike(pattern, escape="\\")
            | Source.organization.ilike(pattern, escape="\\")
        )
    rows, total = _page(session, stmt.order_by(Source.slug), params)
    return Page[AdminSource].build([AdminSource.model_validate(r) for r in rows], total, params)


def source_detail(session: Session, slug: str) -> AdminSourceDetail:
    return AdminSourceDetail.model_validate(get_source(session, slug))


def source_quality(session: Session, slug: str, now: datetime | None = None) -> QualityReport:
    source = get_source(session, slug)
    filled = [name for name in _QUALITY_FIELDS if getattr(source, name)]
    facts = SourceFacts(
        authority_level=source.authority_level.value,
        exam_codes=list(source.exam_codes),
        category=source.category.value,
        filled_fields=filled,
        expected_fields=_QUALITY_FIELDS,
        link_check_status=source.link_check_status.value,
        last_successful_check_at=source.last_successful_check_at,
        total_checks=source.total_checks,
        successful_checks=source.successful_checks,
        license_verification_status=source.license_verification_status.value,
        has_terms_url=source.terms_url is not None,
        has_licensing_url=source.licensing_url is not None,
        review_status=source.review_status.value,
    )
    indicators = assess_source(facts, now=now or datetime.now(UTC))
    return QualityReport(
        source=source.slug,
        indicators=[
            QualityIndicatorOut(dimension=i.dimension, level=i.level, reasons=list(i.reasons))
            for i in indicators
        ],
    )


# ------------------------------------------------------------------ jobs and runs
def list_jobs(
    session: Session, params: PageParams, *, status: JobStatus | None, source: str | None
) -> Page[JobOut]:
    stmt = select(DiscoveryJob)
    if status is not None:
        stmt = stmt.where(DiscoveryJob.status == status)
    if source is not None:
        stmt = stmt.where(DiscoveryJob.source_id == get_source(session, source).id)
    rows, total = _page(session, stmt.order_by(DiscoveryJob.created_at.desc()), params)
    return Page[JobOut].build([JobOut.model_validate(r) for r in rows], total, params)


def list_runs(
    session: Session, params: PageParams, *, status: RunStatus | None, source: str | None
) -> Page[RunOut]:
    stmt = select(DiscoveryRun)
    if status is not None:
        stmt = stmt.where(DiscoveryRun.status == status)
    if source is not None:
        stmt = stmt.where(DiscoveryRun.source_id == get_source(session, source).id)
    rows, total = _page(session, stmt.order_by(DiscoveryRun.started_at.desc()), params)
    return Page[RunOut].build([RunOut.model_validate(r) for r in rows], total, params)


def run_detail(session: Session, run_id: uuid.UUID) -> RunDetail:
    run = session.get(DiscoveryRun, run_id)
    if run is None:
        raise NotFoundError("Run was not found.")
    events = session.scalars(
        select(DiscoveryEvent)
        .where(DiscoveryEvent.run_id == run.id)
        .order_by(DiscoveryEvent.id)
        .limit(MAX_RUN_EVENTS + 1)
    ).all()
    return RunDetail(
        **RunOut.model_validate(run).model_dump(),
        events=[EventOut.model_validate(e) for e in events[:MAX_RUN_EVENTS]],
        events_truncated=len(events) > MAX_RUN_EVENTS,
    )


# ------------------------------------------------------------------ resources
def list_resources(
    session: Session,
    params: PageParams,
    *,
    status: ReviewStatus | None = None,
    source: str | None = None,
    category: ResourceCategory | None = None,
    exam: str | None = None,
    duplicates_only: bool = False,
    missing_only: bool = False,
    query: str | None = None,
) -> Page[AdminResource]:
    stmt = select(ResourceRecord)
    if status is not None:
        stmt = stmt.where(ResourceRecord.verification_status == status)
    if source is not None:
        stmt = stmt.where(ResourceRecord.source_id == get_source(session, source).id)
    if category is not None:
        stmt = stmt.where(ResourceRecord.resource_category == category)
    if exam is not None:
        stmt = stmt.where(ResourceRecord.exam_codes.contains([exam]))
    if duplicates_only:
        stmt = stmt.where(ResourceRecord.possible_duplicate_of_id.is_not(None))
    if missing_only:
        stmt = stmt.where(ResourceRecord.missing_since.is_not(None))
    if query:
        stmt = stmt.where(ResourceRecord.title.ilike(like_pattern(query), escape="\\"))
    rows, total = _page(
        session, stmt.order_by(ResourceRecord.created_at.desc(), ResourceRecord.id), params
    )
    return Page[AdminResource].build([AdminResource.model_validate(r) for r in rows], total, params)


def resource_detail(session: Session, resource_id: uuid.UUID) -> AdminResourceDetail:
    record = get_resource(session, resource_id)
    classifications = session.scalars(
        select(ResourceClassification)
        .where(ResourceClassification.resource_id == record.id)
        .order_by(ResourceClassification.dimension, ResourceClassification.value)
    ).all()
    snapshots = session.scalar(
        select(func.count())
        .select_from(ResourceSnapshot)
        .where(ResourceSnapshot.resource_id == record.id)
    )
    base = AdminResource.model_validate(record).model_dump()
    detail_fields = {
        name: getattr(record, name)
        for name in AdminResourceDetail.model_fields
        if name not in base and name not in ("classifications", "snapshot_count")
    }
    return AdminResourceDetail(
        **base,
        **detail_fields,
        classifications=[ClassificationOut.model_validate(c) for c in classifications],
        snapshot_count=snapshots or 0,
    )


# ------------------------------------------------------------------ changes
def list_changes(
    session: Session,
    params: PageParams,
    *,
    status: ChangeStatus | None,
    requires_verification: bool | None,
    source: str | None,
) -> Page[ChangeOut]:
    stmt = select(ChangeEvent)
    if status is not None:
        stmt = stmt.where(ChangeEvent.status == status)
    if requires_verification is not None:
        stmt = stmt.where(ChangeEvent.requires_verification.is_(requires_verification))
    if source is not None:
        stmt = stmt.where(ChangeEvent.source_id == get_source(session, source).id)
    rows, total = _page(session, stmt.order_by(ChangeEvent.created_at.desc()), params)
    return Page[ChangeOut].build([ChangeOut.model_validate(r) for r in rows], total, params)


def review_change(
    session: Session, change_id: uuid.UUID, *, status: ChangeStatus, actor: str, notes: str
) -> ChangeEvent:
    change = session.get(ChangeEvent, change_id)
    if change is None:
        raise NotFoundError("Change event was not found.")
    change.status = status
    change.reviewed_by = actor[:120]
    change.reviewed_at = datetime.now(UTC)
    change.review_notes = notes
    session.flush()
    return change


# ------------------------------------------------------------------ statistics
def _counts(session: Session, column: InstrumentedAttribute[Any]) -> dict[str, int]:
    rows = session.execute(select(column, func.count()).group_by(column)).all()
    result: dict[str, int] = {}
    for key, count in rows:
        result[str(getattr(key, "value", key))] = int(count)
    return result


def stats(session: Session) -> DiscoveryStats:
    def count(entity: type[Source | ResourceRecord | ChangeEvent], *conditions: Any) -> int:
        stmt = select(func.count()).select_from(entity).where(*conditions)
        return session.scalar(stmt) or 0

    return DiscoveryStats(
        registered_sources=count(Source),
        sources_with_discovery_config=count(Source, Source.crawl_policy != CrawlPolicy.NONE),
        sources_discovery_enabled=count(Source, Source.discovery_enabled.is_(True)),
        sources_successfully_checked=count(Source, Source.last_successful_check_at.is_not(None)),
        sources_failing=count(Source, Source.consecutive_failures > 0),
        suspended_sources=count(Source, Source.suspended_at.is_not(None)),
        resource_records=count(ResourceRecord),
        resources_by_status=_counts(session, ResourceRecord.verification_status),
        publicly_visible_resources=count(
            ResourceRecord,
            ResourceRecord.verification_status.in_(list(PUBLIC_VISIBLE_STATUSES)),
            ResourceRecord.public_display_status.in_(list(PUBLIC_DISPLAY_PERMISSIONS)),
        ),
        restricted_resources=count(
            ResourceRecord, ResourceRecord.verification_status == ReviewStatus.RESTRICTED
        ),
        possible_duplicates=count(
            ResourceRecord, ResourceRecord.possible_duplicate_of_id.is_not(None)
        ),
        open_changes_requiring_verification=count(
            ChangeEvent,
            ChangeEvent.status == ChangeStatus.OPEN,
            ChangeEvent.requires_verification.is_(True),
        ),
        runs_by_status=_counts(session, DiscoveryRun.status),
        jobs_by_status=_counts(session, DiscoveryJob.status),
    )
