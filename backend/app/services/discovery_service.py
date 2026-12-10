"""Run discovery for a source and persist the results.

Responsibilities:

* Gate every run on the source's state (crawl policy, suspension, metadata permission).
* Run the network part (``data_pipeline.discovery``) with **no database transaction
  open**, then persist in one short transaction.
* Upsert resource records idempotently (unique canonical URL / external id),
  never touching rights or review fields, and never rewriting the descriptive
  metadata of a record a reviewer has already looked at: changes to those are
  recorded as change events flagged for verification instead.
* Keep snapshots of observed metadata (not page content), detect removals and
  reappearances, update source health counters and write an audit trail.

Transactions: this service commits. Callers pass a session factory, not a session.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import unquote, urlsplit

from pydantic import ValidationError
from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import NotFoundError, PolicyViolationError
from app.models.discovery import (
    ChangeEvent,
    DiscoveryEvent,
    DiscoveryRun,
    ResourceClassification,
    ResourceSnapshot,
)
from app.models.enums import (
    ChangeType,
    ClassificationDimension,
    ConfidenceLevel,
    ContentLanguage,
    CrawlPolicy,
    DiscoveryFrequency,
    DiscoveryMethod,
    EventOutcome,
    PermissionStatus,
    RecordOrigin,
    ResourceCategory,
    ReviewStatus,
    RobotsStatus,
    RunStatus,
    SourceAuthority,
)
from app.models.exam import Exam
from app.models.resource import ResourceRecord, Source
from data_pipeline.classification import ClassificationInput, RuleBasedClassifier
from data_pipeline.deduplication.fingerprints import metadata_fingerprint, title_fingerprint
from data_pipeline.discovery.adapters import KnownResource
from data_pipeline.discovery.config import (
    DEFAULT_USER_AGENT,
    DiscoveryLimits,
    SourceDiscoveryConfig,
    SourceSpec,
)
from data_pipeline.discovery.engine import DiscoveryEngine
from data_pipeline.discovery.imports import (
    ImportFormat,
    ImportResult,
    ImportRow,
    RowProblem,
    parse_import,
    to_item,
)
from data_pipeline.discovery.models import (
    ClassifiedItem,
    DiscoveredItem,
    DiscoveryReport,
    MethodName,
    MethodResult,
)

# Reviewed records keep their curated metadata; discovery only flags changes.
_CURATED_STATUSES = frozenset(
    {ReviewStatus.PENDING_REVIEW, ReviewStatus.APPROVED, ReviewStatus.RESTRICTED}
)
# Changes from these publishers may alter examination rules: always flag them.
_AUTHORITATIVE = frozenset({SourceAuthority.OFFICIAL_EXAM_BODY, SourceAuthority.GOVERNMENT})
_BLOCKING_PERMISSIONS = frozenset({PermissionStatus.NOT_ALLOWED, PermissionStatus.EXPIRED})
_FREQUENCY_DAYS = {
    DiscoveryFrequency.DAILY: 1,
    DiscoveryFrequency.WEEKLY: 7,
    DiscoveryFrequency.MONTHLY: 30,
}
MAX_EVENTS_PER_RUN = 2000
MAX_ERROR_SUMMARY = 2000


class DiscoveryNotPermittedError(PolicyViolationError):
    code = "discovery_not_permitted"
    default_message = "Discovery is not permitted for this source."


# ---------------------------------------------------------------------------- gating
def discovery_blockers(source: Source) -> list[str]:
    """Reasons a source may not be discovered at all (empty list = may run)."""
    blockers: list[str] = []
    if source.suspended_at is not None:
        blockers.append(f"source is suspended ({source.suspension_reason or 'no reason given'})")
    if source.crawl_policy is CrawlPolicy.NONE:
        blockers.append("crawl policy is 'none'")
    if source.metadata_collection_status in _BLOCKING_PERMISSIONS:
        blockers.append(
            f"metadata collection permission is '{source.metadata_collection_status.value}'"
        )
    if source.review_status in (ReviewStatus.REJECTED, ReviewStatus.ARCHIVED):
        blockers.append(f"source review status is '{source.review_status.value}'")
    if not source.approved_domains:
        blockers.append("no approved domains")
    if not source.discovery_config.get("methods"):
        blockers.append("no discovery methods configured")
    return blockers


def registration_blockers(source: Source) -> list[str]:
    """Reasons metadata may not be registered by hand or imported for a source.

    No network access is involved, so the crawl policy does not apply, but a
    suspended, rejected or archived source and a refused metadata permission do.
    """
    blockers: list[str] = []
    if source.suspended_at is not None:
        blockers.append(f"source is suspended ({source.suspension_reason or 'no reason given'})")
    if source.metadata_collection_status in _BLOCKING_PERMISSIONS:
        blockers.append(
            f"metadata collection permission is '{source.metadata_collection_status.value}'"
        )
    if source.review_status in (ReviewStatus.REJECTED, ReviewStatus.ARCHIVED):
        blockers.append(f"source review status is '{source.review_status.value}'")
    if not source.approved_domains:
        blockers.append("no approved domains to check resource URLs against")
    return blockers


def source_spec(source: Source) -> SourceSpec:
    try:
        config = SourceDiscoveryConfig.model_validate(source.discovery_config)
    except ValidationError as exc:
        raise DiscoveryNotPermittedError(
            f"Source '{source.slug}' has an invalid discovery configuration."
        ) from exc
    return SourceSpec(
        slug=source.slug,
        crawl_policy=source.crawl_policy.value,  # type: ignore[arg-type]
        approved_domains=tuple(source.approved_domains),
        config=config,
        category=source.category.value,
        exam_codes=tuple(source.exam_codes),
        subject_codes=tuple(source.subject_codes),
        languages=tuple(source.languages),
    )


# ---------------------------------------------------------------------------- results
@dataclass
class PersistStats:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: int = 0
    changes: int = 0
    missing: int = 0
    would_create: int = 0
    resource_ids: list[uuid.UUID] = field(default_factory=list[uuid.UUID])


@dataclass(frozen=True)
class RunOutcome:
    run_id: uuid.UUID
    status: RunStatus
    report: DiscoveryReport
    stats: PersistStats
    problems: tuple[RowProblem, ...] = ()


EngineFactory = Callable[[], DiscoveryEngine]


def engine_factory_for(settings: Settings) -> EngineFactory:
    """Engines whose User-Agent carries the configured contact URL, if any."""
    agent = DEFAULT_USER_AGENT
    if settings.discovery_contact_url:
        agent = f"{DEFAULT_USER_AGENT[:-1]}; +{settings.discovery_contact_url})"
    limits = DiscoveryLimits(user_agent=agent)
    return lambda: DiscoveryEngine(limits=limits)


def _fallback_title(url: str) -> str:
    """A readable title from the URL path when the source gave none."""
    path = unquote(urlsplit(url).path).rstrip("/")
    tail = path.rsplit("/", 1)[-1] if path else ""
    return (tail or urlsplit(url).hostname or url)[:500]


def _language(value: str) -> ContentLanguage:
    try:
        return ContentLanguage(value)
    except ValueError:
        return ContentLanguage.UNKNOWN


def _category(value: str) -> ResourceCategory:
    try:
        return ResourceCategory(value)
    except ValueError:
        return ResourceCategory.UNKNOWN


def _fingerprint_values(item: ClassifiedItem) -> dict[str, Any]:
    it = item.item
    http = it.http
    return {
        "title": it.title,
        "description": it.description,
        "publication_date": it.publication_date,
        "modified_date": it.modified_date,
        "final_url": http.final_url if http else None,
        "etag": http.etag if http else None,
        "last_modified": http.last_modified if http else None,
        "declared_license": it.declared_license,
    }


class DiscoveryService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        engine_factory: EngineFactory = DiscoveryEngine,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session_factory = session_factory
        self._engine_factory = engine_factory
        self._now = now

    # ------------------------------------------------------------------ entry point
    def run_source(
        self,
        slug: str,
        *,
        initiated_by: str,
        dry_run: bool = False,
        max_pages: int | None = None,
        job_id: uuid.UUID | None = None,
        is_cancelled: Callable[[], bool] = lambda: False,
    ) -> RunOutcome:
        if not initiated_by.strip():
            raise PolicyViolationError("An operator identifier is required.")
        # 1. Validate and record the start (short transaction).
        with self._session_factory() as session:
            source = session.scalars(select(Source).where(Source.slug == slug)).one_or_none()
            if source is None:
                raise NotFoundError(f"Source '{slug}' was not found.")
            blockers = discovery_blockers(source)
            if blockers:
                raise DiscoveryNotPermittedError(
                    f"Discovery is not permitted for '{slug}': " + "; ".join(blockers) + "."
                )
            spec = source_spec(source)
            known = self._known(session, source.id)
            run = DiscoveryRun(
                source_id=source.id,
                job_id=job_id,
                status=RunStatus.RUNNING,
                dry_run=dry_run,
                methods=[m.type for m in spec.config.methods],
                initiated_by=initiated_by[:120],
                started_at=self._now(),
            )
            session.add(run)
            source.last_attempted_check_at = run.started_at
            session.commit()
            run_id, source_id = run.id, source.id

        # 2. Network work, no transaction held.
        try:
            report = self._engine_factory().run(
                spec, known=known, max_pages=max_pages, is_cancelled=is_cancelled
            )
        except Exception as exc:
            self._fail_run(run_id, source_id, f"{type(exc).__name__}: {exc}")
            raise

        # 3. Persist (one transaction).
        with self._session_factory() as session:
            run = session.get_one(DiscoveryRun, run_id)
            source = session.get_one(Source, source_id)
            stats = (
                self._preview(session, report)
                if dry_run
                else self._persist(session, source, run, report)
            )
            status = self._finish(session, source, run, report, stats)
            session.commit()
        return RunOutcome(run_id=run_id, status=status, report=report, stats=stats)

    # ------------------------------------------------------------------ manual / import
    def register(
        self, slug: str, row: ImportRow, *, initiated_by: str, dry_run: bool = False
    ) -> RunOutcome:
        """Register one resource by hand. Metadata only; nothing is fetched."""

        def build(source: Source) -> ImportResult:
            item = to_item(
                row,
                source_slug=source.slug,
                domains=source.approved_domains,
                method="manual",
                now=self._now,
            )
            return ImportResult(items=[item])

        return self._import(slug, "manual", build, initiated_by=initiated_by, dry_run=dry_run)

    def import_file(
        self,
        slug: str,
        data: bytes,
        fmt: ImportFormat,
        *,
        initiated_by: str,
        dry_run: bool = False,
    ) -> RunOutcome:
        """Import resource metadata from a CSV/JSON file. Invalid rows are reported."""

        def build(source: Source) -> ImportResult:
            return parse_import(
                data, fmt, source_slug=source.slug, domains=source.approved_domains, now=self._now
            )

        return self._import(
            slug, "structured_import", build, initiated_by=initiated_by, dry_run=dry_run
        )

    def _import(
        self,
        slug: str,
        method: MethodName,
        build: Callable[[Source], ImportResult],
        *,
        initiated_by: str,
        dry_run: bool,
    ) -> RunOutcome:
        if not initiated_by.strip():
            raise PolicyViolationError("An operator identifier is required.")
        classifier = RuleBasedClassifier()
        with self._session_factory() as session:
            source = session.scalars(select(Source).where(Source.slug == slug)).one_or_none()
            if source is None:
                raise NotFoundError(f"Source '{slug}' was not found.")
            blockers = registration_blockers(source)
            if blockers:
                raise DiscoveryNotPermittedError(
                    f"Registration is not permitted for '{slug}': " + "; ".join(blockers) + "."
                )
            parsed = build(source)
            started = self._now()
            report = DiscoveryReport(
                source_slug=slug,
                started_at=started,
                finished_at=started,
                methods=[MethodResult(method=method, items=len(parsed.items), complete=True)],
                partial_listing=True,
            )
            report.items = [
                ClassifiedItem(item, classifier.classify(self._classification_input(item, source)))
                for item in parsed.items
            ]
            run = DiscoveryRun(
                source_id=source.id,
                status=RunStatus.RUNNING,
                dry_run=dry_run,
                methods=[method],
                initiated_by=initiated_by[:120],
                started_at=started,
            )
            session.add(run)
            session.flush()
            stats = (
                self._preview(session, report)
                if dry_run
                else self._persist(session, source, run, report)
            )
            status = self._finish_import(run, report, stats, parsed.problems)
            session.commit()
            return RunOutcome(
                run_id=run.id,
                status=status,
                report=report,
                stats=stats,
                problems=tuple(parsed.problems),
            )

    @staticmethod
    def _classification_input(item: DiscoveredItem, source: Source) -> ClassificationInput:
        return ClassificationInput.from_item(
            item,
            source_category=source.category.value,
            source_exam_codes=tuple(source.exam_codes),
            source_subject_codes=tuple(source.subject_codes),
        )

    def _finish_import(
        self,
        run: DiscoveryRun,
        report: DiscoveryReport,
        stats: PersistStats,
        problems: Sequence[RowProblem],
    ) -> RunStatus:
        # Source health counters describe network checks, so they are left alone.
        if problems and report.items:
            status = RunStatus.PARTIALLY_SUCCEEDED
        elif problems:
            status = RunStatus.FAILED
        else:
            status = RunStatus.SUCCEEDED
        run.status = status
        run.finished_at = self._now()
        run.complete = False  # never a full listing of the source
        run.items_found = len(report.items)
        run.resources_created = stats.created if not run.dry_run else stats.would_create
        run.resources_updated = stats.updated
        run.resources_unchanged = stats.unchanged
        run.duplicates = stats.duplicates
        run.errors = len(problems)
        run.changes_detected = stats.changes
        summary = "; ".join(f"row {p.row}: {p.message}" for p in problems)
        run.error_summary = summary[:MAX_ERROR_SUMMARY] or None
        return status

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _known(session: Session, source_id: uuid.UUID) -> dict[str, KnownResource]:
        rows = session.execute(
            select(
                ResourceRecord.source_url,
                ResourceRecord.http_etag,
                ResourceRecord.http_last_modified,
            ).where(
                ResourceRecord.source_id == source_id,
                (ResourceRecord.http_etag.is_not(None))
                | (ResourceRecord.http_last_modified.is_not(None)),
            )
        ).all()
        return {url: KnownResource(etag=etag, last_modified=lm) for url, etag, lm in rows}

    def _fail_run(self, run_id: uuid.UUID, source_id: uuid.UUID, message: str) -> None:
        with self._session_factory() as session:
            run = session.get_one(DiscoveryRun, run_id)
            run.status = RunStatus.FAILED
            run.finished_at = self._now()
            run.error_summary = message[:MAX_ERROR_SUMMARY]
            source = session.get_one(Source, source_id)
            source.consecutive_failures += 1
            source.total_checks += 1
            session.commit()

    @staticmethod
    def _preview(session: Session, report: DiscoveryReport) -> PersistStats:
        urls = [c.item.canonical_url for c in report.items]
        existing = set(
            session.scalars(
                select(ResourceRecord.source_url).where(ResourceRecord.source_url.in_(urls))
            ).all()
        )
        stats = PersistStats()
        stats.would_create = sum(1 for url in urls if url not in existing)
        stats.unchanged = len(urls) - stats.would_create
        return stats

    def _persist(
        self, session: Session, source: Source, run: DiscoveryRun, report: DiscoveryReport
    ) -> PersistStats:
        stats = PersistStats()
        now = self._now()
        exam_ids: dict[str, uuid.UUID] = dict(session.execute(select(Exam.slug, Exam.id)).all())  # pyright: ignore[reportUnknownArgumentType]
        flag_all = source.authority_level in _AUTHORITATIVE
        for classified in report.items:
            self._upsert(session, source, run, classified, now, exam_ids, flag_all, stats)
        if report.complete and not report.partial_listing:
            self._mark_missing(session, source, run, report, now, stats)
        return stats

    # ------------------------------------------------------------------ upsert
    def _upsert(  # noqa: PLR0917 - internal helper with explicit state
        self,
        session: Session,
        source: Source,
        run: DiscoveryRun,
        classified: ClassifiedItem,
        now: datetime,
        exam_ids: Mapping[str, uuid.UUID],
        flag_all: bool,
        stats: PersistStats,
    ) -> None:
        item, labels = classified.item, classified.classification
        existing = self._find_existing(session, item.canonical_url, item.external_id)
        if existing is not None and existing.source_id != source.id:
            # Same resource already registered by another source: never merge.
            stats.duplicates += 1
            return
        fingerprint = metadata_fingerprint(_fingerprint_values(classified))
        if existing is None:
            record = self._insert(session, source, run, classified, now, exam_ids, fingerprint)
            if record is None:  # lost a race with a concurrent run: treat as seen
                stats.duplicates += 1
                return
            stats.created += 1
            stats.changes += 1
            stats.resource_ids.append(record.id)
            self._snapshot(session, record, run, classified, fingerprint, version=1)
            self._classifications(session, record, classified)
            session.add(
                ChangeEvent(
                    source_id=source.id,
                    resource_id=record.id,
                    run_id=run.id,
                    change_type=ChangeType.NEW_RESOURCE,
                    new_value=record.source_url,
                    requires_verification=False,
                )
            )
            return

        stats.resource_ids.append(existing.id)
        changed = self._observe(session, source, run, existing, classified, now, flag_all, stats)
        if existing.metadata_fingerprint != fingerprint and not (
            item.http is not None and item.http.status == 304
        ):
            version = (
                session.scalar(
                    select(func.max(ResourceSnapshot.version)).where(
                        ResourceSnapshot.resource_id == existing.id
                    )
                )
                or 0
            ) + 1
            self._snapshot(session, existing, run, classified, fingerprint, version=version)
            existing.metadata_fingerprint = fingerprint
            changed = True
        if existing.verification_status not in _CURATED_STATUSES:
            self._classifications(session, existing, classified)
            existing.resource_category = _category(labels.resource_type.value)
            existing.language = _language(labels.language.value)
            existing.exam_codes = [label.value for label in labels.exams]
            existing.subject_codes = [label.value for label in labels.subjects]
            existing.classification_confidence = ConfidenceLevel(labels.overall_confidence)
        if changed:
            stats.updated += 1
        else:
            stats.unchanged += 1

    @staticmethod
    def _find_existing(
        session: Session, url: str, external_id: str | None
    ) -> ResourceRecord | None:
        record = session.scalars(
            select(ResourceRecord).where(ResourceRecord.source_url == url)
        ).one_or_none()
        if record is None and external_id:
            record = session.scalars(
                select(ResourceRecord).where(ResourceRecord.external_id == external_id)
            ).one_or_none()
        return record

    def _insert(  # noqa: PLR0917 - internal helper with explicit state
        self,
        session: Session,
        source: Source,
        run: DiscoveryRun,
        classified: ClassifiedItem,
        now: datetime,
        exam_ids: Mapping[str, uuid.UUID],
        fingerprint: str,
    ) -> ResourceRecord | None:
        item, labels = classified.item, classified.classification
        http = item.http
        title = item.title or _fallback_title(item.canonical_url)
        best_exam = next(
            (label.value for label in labels.exams if label.confidence in ("high", "medium")),
            None,
        )
        duplicate_of = None
        title_fp = title_fingerprint(item.title)
        if title_fp is not None:
            duplicate_of = session.scalar(
                select(ResourceRecord.id)
                .where(ResourceRecord.title_fingerprint == title_fp)
                .order_by(ResourceRecord.created_at)
                .limit(1)
            )
        values: dict[str, Any] = {
            "id": uuid.uuid4(),
            "title": title[:500],
            "source_id": source.id,
            "source_url": item.canonical_url,
            "resource_category": _category(labels.resource_type.value),
            "exam_id": exam_ids.get(best_exam) if best_exam else None,
            "language": _language(labels.language.value),
            "publication_date": item.publication_date,
            "retrieval_date": now.date(),
            "record_origin": RecordOrigin.DISCOVERY,
            "description": item.description,
            "discovered_url": item.url[:2000],
            "final_url": (http.final_url if http else None),
            "external_id": item.external_id,
            "discovery_method": DiscoveryMethod(item.method),
            "first_seen_at": now,
            "last_seen_at": now,
            "last_run_id": run.id,
            "http_status": http.status if http else None,
            "http_etag": (http.etag or None) if http else None,
            "http_last_modified": (http.last_modified or None) if http else None,
            "content_type": (http.content_type or None) if http else None,
            "declared_license": item.declared_license,
            "title_fingerprint": title_fp,
            "metadata_fingerprint": fingerprint,
            "possible_duplicate_of_id": duplicate_of,
            "exam_codes": [label.value for label in labels.exams],
            "subject_codes": [label.value for label in labels.subjects],
            "classification_confidence": ConfidenceLevel(labels.overall_confidence),
            "review_notes": item.access_note,
            # Every rights and review field keeps its deny-by-default model default.
        }
        result = session.execute(
            insert(ResourceRecord)
            .values(**values)
            .on_conflict_do_nothing(index_elements=[ResourceRecord.source_url])
            .returning(ResourceRecord.id)
        )
        inserted = result.scalar_one_or_none()
        if inserted is None:
            return None
        return session.get_one(ResourceRecord, inserted)

    def _observe(  # noqa: PLR0917 - internal helper with explicit state
        self,
        session: Session,
        source: Source,
        run: DiscoveryRun,
        record: ResourceRecord,
        classified: ClassifiedItem,
        now: datetime,
        flag_all: bool,
        stats: PersistStats,
    ) -> bool:
        """Update observation fields and record content changes. Returns True if changed."""
        item = classified.item
        http = item.http
        curated = record.verification_status in _CURATED_STATUSES
        flag = curated or flag_all
        changed = False
        record.last_seen_at = now
        record.last_run_id = run.id
        if record.missing_since is not None:
            self._change(session, source, run, record, ChangeType.REAPPEARED, None, None, flag)
            record.missing_since = None
            stats.changes += 1
            changed = True
        if http is not None and http.status == 304:
            return changed

        comparisons: list[tuple[ChangeType, str, object]] = [
            (ChangeType.TITLE_CHANGED, "title", item.title),
            (ChangeType.DESCRIPTION_CHANGED, "description", item.description),
            (ChangeType.PUBLICATION_DATE_CHANGED, "publication_date", item.publication_date),
            (ChangeType.LICENSE_REFERENCE_CHANGED, "declared_license", item.declared_license),
        ]
        if http is not None:
            comparisons += [
                (ChangeType.REDIRECT_CHANGED, "final_url", http.final_url),
                (ChangeType.ETAG_CHANGED, "http_etag", http.etag or None),
                (
                    ChangeType.LAST_MODIFIED_CHANGED,
                    "http_last_modified",
                    http.last_modified or None,
                ),
            ]
        for change_type, attribute, observed in comparisons:
            if observed is None:
                continue  # unknown now is not a change; never erase known values
            current = getattr(record, attribute)
            if current == observed:
                continue
            descriptive = attribute in ("title", "description", "publication_date")
            if current is not None or not descriptive:
                self._change(
                    session,
                    source,
                    run,
                    record,
                    change_type,
                    None if current is None else str(current),
                    str(observed),
                    flag or change_type is ChangeType.LICENSE_REFERENCE_CHANGED,
                )
                stats.changes += 1
            if not (curated and descriptive):
                setattr(record, attribute, observed)
                if attribute == "title":
                    record.title_fingerprint = title_fingerprint(str(observed))
            changed = True
        if http is not None:
            record.http_status = http.status
            if http.content_type:
                record.content_type = http.content_type
        return changed

    @staticmethod
    def _change(  # noqa: PLR0917 - internal helper with explicit state
        session: Session,
        source: Source,
        run: DiscoveryRun,
        record: ResourceRecord,
        change_type: ChangeType,
        old: str | None,
        new: str | None,
        requires_verification: bool,
    ) -> None:
        session.add(
            ChangeEvent(
                source_id=source.id,
                resource_id=record.id,
                run_id=run.id,
                change_type=change_type,
                old_value=old[:2000] if old else None,
                new_value=new[:2000] if new else None,
                requires_verification=requires_verification,
            )
        )

    @staticmethod
    def _snapshot(
        session: Session,
        record: ResourceRecord,
        run: DiscoveryRun,
        classified: ClassifiedItem,
        fingerprint: str,
        *,
        version: int,
    ) -> None:
        item, http = classified.item, classified.item.http
        session.add(
            ResourceSnapshot(
                resource_id=record.id,
                run_id=run.id,
                version=version,
                title=(item.title or record.title)[:500],
                description=item.description,
                publication_date=item.publication_date,
                final_url=http.final_url if http else None,
                http_status=http.status if http else None,
                http_etag=http.etag if http else None,
                http_last_modified=http.last_modified if http else None,
                content_type=http.content_type if http else None,
                declared_license=item.declared_license,
                metadata_fingerprint=fingerprint,
            )
        )

    @staticmethod
    def _classifications(
        session: Session, record: ResourceRecord, classified: ClassifiedItem
    ) -> None:
        labels = classified.classification
        session.execute(
            delete(ResourceClassification).where(
                ResourceClassification.resource_id == record.id,
                ResourceClassification.classifier == labels.classifier,
            )
        )
        rows: Iterable[tuple[ClassificationDimension, Sequence[Any]]] = (
            (ClassificationDimension.RESOURCE_TYPE, [labels.resource_type]),
            (ClassificationDimension.LANGUAGE, [labels.language]),
            (ClassificationDimension.EXAM, labels.exams),
            (ClassificationDimension.SUBJECT, labels.subjects),
        )
        for dimension, items in rows:
            for label in items:
                session.add(
                    ResourceClassification(
                        resource_id=record.id,
                        dimension=dimension,
                        value=label.value[:80],
                        confidence=ConfidenceLevel(label.confidence),
                        evidence=list(label.evidence)[:20],
                        classifier=labels.classifier,
                    )
                )

    def _mark_missing(  # noqa: PLR0917 - internal helper with explicit state
        self,
        session: Session,
        source: Source,
        run: DiscoveryRun,
        report: DiscoveryReport,
        now: datetime,
        stats: PersistStats,
    ) -> None:
        """Only a complete run can say something disappeared."""
        methods = [DiscoveryMethod(m.method) for m in report.methods if m.method != "manual"]
        missing = session.scalars(
            select(ResourceRecord).where(
                ResourceRecord.source_id == source.id,
                ResourceRecord.discovery_method.in_(methods),
                ResourceRecord.missing_since.is_(None),
                (ResourceRecord.last_run_id.is_(None)) | (ResourceRecord.last_run_id != run.id),
            )
        ).all()
        for record in missing:
            record.missing_since = now
            flag = record.verification_status in _CURATED_STATUSES
            self._change(
                session, source, run, record, ChangeType.REMOVED, record.source_url, None, flag
            )
            stats.missing += 1
            stats.changes += 1

    # ------------------------------------------------------------------ finish
    def _finish(
        self,
        session: Session,
        source: Source,
        run: DiscoveryRun,
        report: DiscoveryReport,
        stats: PersistStats,
    ) -> RunStatus:
        now = self._now()
        if report.cancelled:
            status = RunStatus.CANCELLED
        elif report.complete:
            status = RunStatus.SUCCEEDED
        elif any(m.error_code is None and (m.complete or m.items) for m in report.methods):
            # Partial only if some method actually produced something; a method whose
            # every request failed found nothing and the run counts as failed.
            status = RunStatus.PARTIALLY_SUCCEEDED
        else:
            status = RunStatus.FAILED
        run.status = status
        run.finished_at = now
        run.complete = report.complete
        run.pages_fetched = report.pages_fetched
        run.requests_made = report.requests_made
        run.items_found = len(report.items)
        run.resources_created = stats.created if not run.dry_run else stats.would_create
        run.resources_updated = stats.updated
        run.resources_unchanged = stats.unchanged
        run.duplicates = report.duplicates_in_run + stats.duplicates
        run.errors = report.errors
        run.changes_detected = stats.changes
        problems = [
            f"{m.method}: {m.error_code}{' - ' + m.error if m.error else ''}"
            for m in report.methods
            if m.error_code
        ]
        run.error_summary = "; ".join(problems)[:MAX_ERROR_SUMMARY] or None
        for event in report.events[:MAX_EVENTS_PER_RUN]:
            session.add(
                DiscoveryEvent(
                    run_id=run.id,
                    action=event.action[:40],
                    outcome=EventOutcome(event.outcome),
                    url=event.url[:2000] if event.url else None,
                    http_status=event.http_status,
                    error_code=event.error_code[:80] if event.error_code else None,
                    detail=event.detail,
                )
            )

        succeeded = status in (RunStatus.SUCCEEDED, RunStatus.PARTIALLY_SUCCEEDED)
        source.total_checks += 1
        if succeeded:
            source.successful_checks += 1
            source.consecutive_failures = 0
            source.last_successful_check_at = now
        elif status is RunStatus.FAILED:
            source.consecutive_failures += 1
        if report.robots_summary != "unknown":
            source.robots_status = RobotsStatus(report.robots_summary)
            source.robots_checked_at = now
        days = _FREQUENCY_DAYS.get(source.discovery_frequency)
        source.next_check_at = (
            now + timedelta(days=days) if source.discovery_enabled and days else None
        )
        return status


def stale_runs(session: Session, older_than: timedelta, now: datetime) -> int:
    """Mark runs left 'running' by a crashed process as failed. Returns the count."""
    result = session.execute(  # an UPDATE always returns a CursorResult
        update(DiscoveryRun)
        .where(DiscoveryRun.status == RunStatus.RUNNING, DiscoveryRun.started_at < now - older_than)
        .values(status=RunStatus.FAILED, finished_at=now, error_summary="abandoned (stale run)")
        .execution_options(synchronize_session=False)
    )
    return cast(CursorResult[Any], result).rowcount
