"""PostgreSQL job queue and scheduler: gating, uniqueness, claiming, retries, stale jobs."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, PolicyViolationError
from app.models.discovery import DiscoveryJob, DiscoveryRun
from app.models.enums import JobStatus, JobTrigger, RunStatus
from app.models.resource import Source
from app.services import rights_service, scheduler
from app.services.discovery_service import DiscoveryNotPermittedError, DiscoveryService
from data_pipeline.tests.discovery_fakes import FakeWeb
from tests.conftest import make_settings
from tests.discovery_support import (
    IELTS,
    Clock,
    configure_source,
    engine_factory,
    session_factory_for,
    sitemap,
)

ACTOR = "test:operator"


def _source(session: Session, slug: str = "ielts-official") -> Source:
    return session.scalars(select(Source).where(Source.slug == slug)).one()


def test_scheduler_is_disabled_by_default(seeded_session: Session) -> None:
    settings = make_settings()
    assert settings.scheduler_enabled is False
    service = DiscoveryService(session_factory_for(seeded_session))
    with pytest.raises(PolicyViolationError, match="disabled"):
        scheduler.Scheduler(settings, session_factory_for(seeded_session), service)


def test_enqueue_refuses_blocked_sources(seeded_session: Session) -> None:
    commercial = seeded_session.scalars(
        select(Source).where(Source.category == "commercial_platform")
    ).first()
    assert commercial is not None
    with pytest.raises(DiscoveryNotPermittedError):
        scheduler.enqueue(seeded_session, commercial, requested_by=ACTOR)


def test_one_active_job_per_source(seeded_session: Session) -> None:
    source = configure_source(seeded_session)
    scheduler.enqueue(seeded_session, source, requested_by=ACTOR)
    with pytest.raises(ConflictError):
        scheduler.enqueue(seeded_session, source, requested_by=ACTOR)
    assert scheduler.active_job_exists(seeded_session, source.id)


def test_claim_respects_concurrency_and_cancellation(seeded_session: Session) -> None:
    clock = Clock()
    first = scheduler.enqueue(seeded_session, configure_source(seeded_session), requested_by=ACTOR)
    second = scheduler.enqueue(
        seeded_session, configure_source(seeded_session, "cambridge-english"), requested_by=ACTOR
    )
    claimed = scheduler.claim(seeded_session, worker_id="w1", now=clock(), max_running=1)
    assert claimed is not None and claimed.id == first.id
    assert (claimed.status, claimed.attempts) == (JobStatus.RUNNING, 1)
    assert scheduler.claim(seeded_session, worker_id="w2", now=clock(), max_running=1) is None

    # Cancelling: queued -> cancelled at once; running -> flagged for the worker.
    assert scheduler.cancel(seeded_session, second.id, clock()).status is JobStatus.CANCELLED
    running = scheduler.cancel(seeded_session, first.id, clock())
    assert running.status is JobStatus.RUNNING and running.cancel_requested
    with pytest.raises(ConflictError):
        scheduler.cancel(seeded_session, second.id, clock())


def test_retry_only_finished_jobs(seeded_session: Session) -> None:
    source = configure_source(seeded_session)
    job = scheduler.enqueue(seeded_session, source, requested_by=ACTOR)
    with pytest.raises(ConflictError):
        scheduler.retry(seeded_session, job.id, requested_by=ACTOR)
    job.status = JobStatus.FAILED
    seeded_session.flush()
    again = scheduler.retry(seeded_session, job.id, requested_by=ACTOR)
    assert (again.trigger, again.retry_of_id, again.status) == (
        JobTrigger.RETRY,
        job.id,
        JobStatus.QUEUED,
    )


def test_stale_jobs_are_requeued_with_backoff(seeded_session: Session) -> None:
    clock = Clock()
    source = configure_source(seeded_session)
    scheduler.enqueue(seeded_session, source, requested_by=ACTOR)
    job = scheduler.claim(seeded_session, worker_id="crashed", now=clock(), max_running=1)
    assert job is not None
    later = clock() + timedelta(hours=2)
    recovered = scheduler.recover_stale(
        seeded_session, now=later, stale_after=timedelta(minutes=30)
    )
    assert recovered == 1
    assert job.status is JobStatus.QUEUED
    assert job.next_attempt_at == later + scheduler.backoff(1)
    assert job.locked_by is None
    # Not due yet: backoff is respected.
    assert scheduler.claim(seeded_session, worker_id="w", now=later, max_running=1) is None


def test_backoff_is_exponential_and_capped() -> None:
    assert [scheduler.backoff(n).total_seconds() / 60 for n in (1, 2, 3, 6, 10)] == [
        2,
        4,
        8,
        60,
        60,
    ]


def test_enqueue_due_only_queues_enabled_due_sources(seeded_session: Session) -> None:
    clock = Clock()
    source = configure_source(seeded_session)
    assert scheduler.enqueue_due(seeded_session, clock()) == 0  # not enabled
    rights_service.enable_discovery(seeded_session, source, actor="op")
    source.next_check_at = clock() - timedelta(minutes=1)
    seeded_session.flush()
    assert scheduler.enqueue_due(seeded_session, clock()) == 1
    assert scheduler.enqueue_due(seeded_session, clock()) == 0  # already queued
    job = seeded_session.scalars(select(DiscoveryJob)).one()
    assert job.trigger is JobTrigger.SCHEDULED


def test_drain_runs_jobs_and_links_runs(seeded_session: Session) -> None:
    web = FakeWeb()
    web.xml(f"{IELTS}/sitemap.xml", sitemap("/a"))
    factory = session_factory_for(seeded_session)
    clock = Clock()
    service = DiscoveryService(factory, engine_factory=engine_factory(web), now=clock)
    source = configure_source(seeded_session)
    job = scheduler.enqueue(seeded_session, source, requested_by=ACTOR)
    seeded_session.commit()

    executed = scheduler.drain(factory, service=service, worker_id="w", now=clock)
    assert executed == 1
    seeded_session.expire_all()
    job = seeded_session.get_one(DiscoveryJob, job.id)
    assert job.status is JobStatus.SUCCEEDED
    run = seeded_session.scalars(select(DiscoveryRun).where(DiscoveryRun.job_id == job.id)).one()
    assert run.status is RunStatus.SUCCEEDED
    assert run.initiated_by == ACTOR


def test_failed_job_is_retried_later_then_gives_up(seeded_session: Session) -> None:
    web = FakeWeb()
    web.add(f"{IELTS}/sitemap.xml", httpx.Response(503))
    factory = session_factory_for(seeded_session)
    clock = Clock()
    service = DiscoveryService(factory, engine_factory=engine_factory(web), now=clock)
    job = scheduler.enqueue(seeded_session, configure_source(seeded_session), requested_by=ACTOR)
    seeded_session.commit()

    for attempt in range(1, job.max_attempts + 1):
        assert scheduler.drain(factory, service=service, worker_id="w", now=clock) == 1
        seeded_session.expire_all()
        current = seeded_session.get_one(DiscoveryJob, job.id)
        if attempt < job.max_attempts:
            assert current.status is JobStatus.QUEUED
            clock.value = current.next_attempt_at or clock.value
        else:
            assert current.status is JobStatus.FAILED
            assert current.finished_at is not None
