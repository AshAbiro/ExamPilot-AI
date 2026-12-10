"""DiscoveryService against the test database, with a fake web (no network)."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.discovery import ChangeEvent, DiscoveryEvent, DiscoveryRun, ResourceSnapshot
from app.models.enums import (
    ChangeType,
    CrawlPolicy,
    DiscoveryMethod,
    PermissionStatus,
    RecordOrigin,
    ReviewStatus,
    RunStatus,
)
from app.models.resource import ResourceRecord, Source
from app.services.discovery_service import DiscoveryNotPermittedError, DiscoveryService
from data_pipeline.discovery.imports import ImportRow
from data_pipeline.tests.discovery_fakes import FakeWeb
from tests.discovery_support import (
    IELTS,
    Clock,
    configure_source,
    engine_factory,
    session_factory_for,
    sitemap,
)

ACTOR = "test:operator"
RIGHTS_COLUMNS = (
    "commercial_use_status",
    "redistribution_status",
    "ai_training_status",
    "metadata_discovery_status",
    "download_status",
    "internal_processing_status",
    "storage_status",
    "derivative_works_status",
    "public_display_status",
)


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(seeded_session: Session, web: FakeWeb, clock: Clock) -> DiscoveryService:
    return DiscoveryService(
        session_factory_for(seeded_session), engine_factory=engine_factory(web), now=clock
    )


def _records(session: Session, slug: str = "ielts-official") -> list[ResourceRecord]:
    session.expire_all()
    return list(
        session.scalars(
            select(ResourceRecord)
            .join(ResourceRecord.source)
            .where(Source.slug == slug, ResourceRecord.record_origin == RecordOrigin.DISCOVERY)
            .order_by(ResourceRecord.source_url)
        )
    )


def _count(session: Session, model: type[object]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]


def test_run_creates_records_with_deny_by_default_rights(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/take-a-test/a", "/take-a-test/b"))
    outcome = service.run_source("ielts-official", initiated_by=ACTOR)

    assert outcome.status is RunStatus.SUCCEEDED
    assert outcome.stats.created == 2
    records = _records(seeded_session)
    assert [r.source_url for r in records] == [f"{IELTS}/take-a-test/a", f"{IELTS}/take-a-test/b"]
    for record in records:
        assert record.verification_status is ReviewStatus.DISCOVERED
        assert record.discovery_method is DiscoveryMethod.SITEMAP
        for column in RIGHTS_COLUMNS:
            assert getattr(record, column) is PermissionStatus.UNKNOWN, column
    run = seeded_session.get_one(DiscoveryRun, outcome.run_id)
    assert (run.status, run.resources_created, run.initiated_by) == (
        RunStatus.SUCCEEDED,
        2,
        ACTOR,
    )
    assert _count(seeded_session, ResourceSnapshot) == 2
    new = seeded_session.scalars(
        select(ChangeEvent).where(ChangeEvent.change_type == ChangeType.NEW_RESOURCE)
    ).all()
    assert len(new) == 2
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    assert (source.total_checks, source.successful_checks, source.consecutive_failures) == (1, 1, 0)
    # Discovery never turns itself on.
    assert source.discovery_enabled is False
    assert source.next_check_at is None


def test_rerun_is_idempotent(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b"))
    service.run_source("ielts-official", initiated_by=ACTOR)
    second = service.run_source("ielts-official", initiated_by=ACTOR)
    assert (second.stats.created, second.stats.unchanged) == (0, 2)
    assert len(_records(seeded_session)) == 2
    assert _count(seeded_session, ResourceSnapshot) == 2  # unchanged: no new snapshot


def test_dry_run_writes_no_resources(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b", "/c"))
    outcome = service.run_source("ielts-official", initiated_by=ACTOR, dry_run=True)
    assert outcome.stats.would_create == 3
    assert _records(seeded_session) == []
    run = seeded_session.get_one(DiscoveryRun, outcome.run_id)
    assert run.dry_run is True
    assert run.resources_created == 3  # reported as "would create"


def test_missing_then_reappeared(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb, clock: Clock
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b"))
    service.run_source("ielts-official", initiated_by=ACTOR)

    clock.value += timedelta(days=7)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a"))
    gone = service.run_source("ielts-official", initiated_by=ACTOR)
    assert gone.stats.missing == 1
    b = next(r for r in _records(seeded_session) if r.source_url.endswith("/b"))
    assert b.missing_since == clock.value

    clock.value += timedelta(days=7)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b"))
    service.run_source("ielts-official", initiated_by=ACTOR)
    b = next(r for r in _records(seeded_session) if r.source_url.endswith("/b"))
    assert b.missing_since is None
    types = set(seeded_session.scalars(select(ChangeEvent.change_type)).all())
    assert {ChangeType.REMOVED, ChangeType.REAPPEARED} <= types


def test_incomplete_run_never_marks_missing(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b"))
    service.run_source("ielts-official", initiated_by=ACTOR)
    web.add(f"{IELTS}/sitemap.xml", httpx.Response(503))
    outcome = service.run_source("ielts-official", initiated_by=ACTOR)
    assert outcome.status is RunStatus.FAILED
    assert outcome.stats.missing == 0
    assert all(r.missing_since is None for r in _records(seeded_session))
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    assert source.consecutive_failures == 1
    events = seeded_session.scalars(
        select(DiscoveryEvent).where(DiscoveryEvent.run_id == outcome.run_id)
    ).all()
    assert events, "network decisions are audited"


def test_curated_record_metadata_is_flagged_not_rewritten(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    page = f"{IELTS}/about-ielts"
    configure_source(seeded_session, methods=[{"type": "direct_url", "urls": [page]}])
    web.page(page, "<html><head><title>About IELTS</title></head></html>")
    service.run_source("ielts-official", initiated_by=ACTOR)
    record = _records(seeded_session)[0]
    assert record.title == "About IELTS"
    record.verification_status = ReviewStatus.PENDING_REVIEW
    seeded_session.flush()

    web.page(page, "<html><head><title>About IELTS (new rules)</title></head></html>")
    outcome = service.run_source("ielts-official", initiated_by=ACTOR)
    assert outcome.stats.updated == 1
    record = _records(seeded_session)[0]
    assert record.title == "About IELTS"  # curated title kept
    change = seeded_session.scalars(
        select(ChangeEvent).where(ChangeEvent.change_type == ChangeType.TITLE_CHANGED)
    ).one()
    assert change.requires_verification is True
    assert change.new_value == "About IELTS (new rules)"
    assert _count(seeded_session, ResourceSnapshot) == 2  # new metadata version kept


def test_cross_source_match_is_counted_never_merged(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    configure_source(seeded_session, "cambridge-english")  # same domain, for the test
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/shared"))
    service.run_source("ielts-official", initiated_by=ACTOR)
    outcome = service.run_source("cambridge-english", initiated_by=ACTOR)
    assert (outcome.stats.created, outcome.stats.duplicates) == (0, 1)
    assert len(_records(seeded_session)) == 1
    assert _records(seeded_session, "cambridge-english") == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("suspend", "suspended"),
        ("no_policy", "crawl policy is 'none'"),
        ("metadata_refused", "metadata collection permission"),
        ("rejected", "review status is 'rejected'"),
    ],
)
def test_blocked_sources_are_refused_before_any_request(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb, change: str, reason: str
) -> None:
    source = configure_source(seeded_session)
    if change == "suspend":
        source.suspended_at = source.created_at
    elif change == "no_policy":
        source.crawl_policy = CrawlPolicy.NONE
    elif change == "metadata_refused":
        source.metadata_collection_status = PermissionStatus.NOT_ALLOWED
    else:
        source.review_status = ReviewStatus.REJECTED
    seeded_session.flush()
    with pytest.raises(DiscoveryNotPermittedError, match=reason):
        service.run_source("ielts-official", initiated_by=ACTOR)
    assert web.requests == []
    assert _count(seeded_session, DiscoveryRun) == 0


def test_commercial_platform_cannot_be_discovered(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    commercial = seeded_session.scalars(
        select(Source).where(Source.category == "commercial_platform")
    ).first()
    assert commercial is not None
    with pytest.raises(DiscoveryNotPermittedError):
        service.run_source(commercial.slug, initiated_by=ACTOR)
    assert web.requests == []


def test_unknown_source_and_missing_actor(service: DiscoveryService) -> None:
    with pytest.raises(NotFoundError):
        service.run_source("no-such-source", initiated_by=ACTOR)
    with pytest.raises(Exception, match="operator identifier"):
        service.run_source("ielts-official", initiated_by="  ")


def test_engine_crash_marks_run_failed(seeded_session: Session, clock: Clock) -> None:
    configure_source(seeded_session)

    def broken() -> object:
        raise RuntimeError("boom")

    service = DiscoveryService(
        session_factory_for(seeded_session),
        engine_factory=broken,  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
        now=clock,
    )
    with pytest.raises(RuntimeError):
        service.run_source("ielts-official", initiated_by=ACTOR)
    seeded_session.expire_all()
    run = seeded_session.scalars(select(DiscoveryRun)).one()
    assert run.status is RunStatus.FAILED
    assert run.error_summary is not None and "boom" in run.error_summary


# ---------------------------------------------------------------- manual / import
def test_manual_registration_needs_no_crawl_policy(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    source.crawl_policy = CrawlPolicy.NONE
    source.discovery_config = {}
    source.discovery_methods = []
    seeded_session.flush()
    row = ImportRow(url=f"{IELTS}/manual-page", title="Manually registered page")
    outcome = service.register("ielts-official", row, initiated_by=ACTOR)
    assert outcome.status is RunStatus.SUCCEEDED
    assert web.requests == []  # nothing fetched
    record = _records(seeded_session)[0]
    assert record.discovery_method is DiscoveryMethod.MANUAL
    assert record.verification_status is ReviewStatus.DISCOVERED


def test_manual_registration_rejects_foreign_domain(
    seeded_session: Session, service: DiscoveryService
) -> None:
    configure_source(seeded_session)
    row = ImportRow(url="https://evil.example.net/page", title="Not this source")
    with pytest.raises(ValueError, match="does not belong"):
        service.register("ielts-official", row, initiated_by=ACTOR)


def test_file_import_reports_bad_rows_and_never_marks_missing(
    seeded_session: Session, service: DiscoveryService, web: FakeWeb
) -> None:
    configure_source(seeded_session)
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a", "/b"))
    service.run_source("ielts-official", initiated_by=ACTOR)
    data = (
        "url,title,exam_codes\r\n"
        f"{IELTS}/c,Imported page,ielts-academic\r\n"
        "https://other.example.com/x,Foreign page,\r\n"
        "ftp://bad,Bad scheme,\r\n"
    ).encode()
    outcome = service.import_file("ielts-official", data, "csv", initiated_by=ACTOR)
    assert outcome.status is RunStatus.PARTIALLY_SUCCEEDED
    assert outcome.stats.created == 1
    assert [p.row for p in outcome.problems] == [2, 3]
    records = _records(seeded_session)
    assert len(records) == 3
    assert all(r.missing_since is None for r in records)
    imported = next(r for r in records if r.source_url.endswith("/c"))
    assert imported.discovery_method is DiscoveryMethod.STRUCTURED_IMPORT
    assert "ielts-academic" in imported.exam_codes


def test_import_refused_for_suspended_source(
    seeded_session: Session, service: DiscoveryService
) -> None:
    source = configure_source(seeded_session)
    source.suspended_at = source.created_at
    seeded_session.flush()
    with pytest.raises(DiscoveryNotPermittedError, match="suspended"):
        service.import_file("ielts-official", b"url,title\r\n", "csv", initiated_by=ACTOR)
