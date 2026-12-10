"""Discovery job queue and a lightweight scheduler, built on PostgreSQL only.

* Jobs live in ``discovery_jobs``. A partial unique index allows at most one
  queued-or-running job per source, so duplicate execution is impossible even
  with several schedulers or API calls racing.
* Workers claim jobs with ``SELECT ... FOR UPDATE SKIP LOCKED``.
* A running job refreshes ``heartbeat_at``; jobs whose heartbeat is older than
  the stale limit (a crashed worker) are requeued or failed.
* Failed attempts are retried with exponential backoff up to ``max_attempts``.
* Cancellation is cooperative: the engine checks before every request.

Nothing here starts on its own. ``Scheduler`` refuses to run unless
``EXAMPILOT_SCHEDULER_ENABLED=true``, and only sources an operator has enabled
(``discovery_enabled``) are ever enqueued automatically.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import structlog
from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError, PolicyViolationError
from app.models.discovery import DiscoveryJob
from app.models.enums import JobStatus, JobTrigger, RunStatus
from app.models.resource import Source
from app.services.discovery_service import (
    DiscoveryNotPermittedError,
    DiscoveryService,
    discovery_blockers,
    stale_runs,
)

logger = structlog.get_logger(__name__)

ACTIVE: Final = (JobStatus.QUEUED, JobStatus.RUNNING)
FINISHED: Final = frozenset(
    {JobStatus.SUCCEEDED, JobStatus.PARTIALLY_SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED}
)
SCHEDULER_ACTOR: Final = "system:scheduler"
_RUN_TO_JOB: Final = {
    RunStatus.SUCCEEDED: JobStatus.SUCCEEDED,
    RunStatus.PARTIALLY_SUCCEEDED: JobStatus.PARTIALLY_SUCCEEDED,
    RunStatus.CANCELLED: JobStatus.CANCELLED,
    RunStatus.FAILED: JobStatus.FAILED,
}
HEARTBEAT_EVERY_SECONDS: Final = 10.0


def backoff(attempt: int) -> timedelta:
    """Delay before retrying after the given failed attempt (2, 4, 8 ... min, max 1 h)."""
    return timedelta(minutes=min(60, 2**attempt))


# ------------------------------------------------------------------ queue operations
def enqueue(
    session: Session,
    source: Source,
    *,
    requested_by: str,
    trigger: JobTrigger = JobTrigger.MANUAL,
    dry_run: bool = False,
    max_pages: int = 50,
    retry_of_id: uuid.UUID | None = None,
) -> DiscoveryJob:
    """Queue a job. Raises ConflictError if the source already has an active job."""
    if not requested_by.strip():
        raise PolicyViolationError("A requester identifier is required.")
    blockers = discovery_blockers(source)
    if blockers:
        raise DiscoveryNotPermittedError(
            f"Discovery is not permitted for '{source.slug}': " + "; ".join(blockers) + "."
        )
    job = DiscoveryJob(
        source_id=source.id,
        trigger=trigger,
        dry_run=dry_run,
        max_pages=max_pages,
        requested_by=requested_by.strip()[:120],
        retry_of_id=retry_of_id,
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"Source '{source.slug}' already has a queued or running job.") from exc
    return job


def enqueue_due(session: Session, now: datetime) -> int:
    """Queue a scheduled job for every enabled source whose next check is due."""
    active = exists().where(
        DiscoveryJob.source_id == Source.id, DiscoveryJob.status.in_(list(ACTIVE))
    )
    due = session.scalars(
        select(Source).where(
            Source.discovery_enabled.is_(True),
            Source.suspended_at.is_(None),
            Source.next_check_at.is_not(None),
            Source.next_check_at <= now,
            ~active,
        )
    ).all()
    queued = 0
    for source in due:
        if discovery_blockers(source):
            continue
        result = session.execute(
            insert(DiscoveryJob)
            .values(
                id=uuid.uuid4(),
                source_id=source.id,
                trigger=JobTrigger.SCHEDULED,
                requested_by=SCHEDULER_ACTOR,
            )
            .on_conflict_do_nothing(
                index_elements=[DiscoveryJob.source_id],
                index_where=text("status IN ('queued', 'running')"),
            )
            .returning(DiscoveryJob.id)
        )
        if result.scalar_one_or_none() is not None:
            queued += 1
    session.flush()
    return queued


def claim(
    session: Session, *, worker_id: str, now: datetime, max_running: int
) -> DiscoveryJob | None:
    """Claim the oldest due job, or None. Safe with concurrent workers."""
    running = session.scalar(
        select(func.count())
        .select_from(DiscoveryJob)
        .where(DiscoveryJob.status == JobStatus.RUNNING)
    )
    if (running or 0) >= max_running:
        return None
    job = session.scalars(
        select(DiscoveryJob)
        .where(
            DiscoveryJob.status == JobStatus.QUEUED,
            or_(DiscoveryJob.next_attempt_at.is_(None), DiscoveryJob.next_attempt_at <= now),
        )
        .order_by(DiscoveryJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if job is None:
        return None
    if job.cancel_requested:
        job.status = JobStatus.CANCELLED
        job.finished_at = now
        session.flush()
        return None
    job.status = JobStatus.RUNNING
    job.locked_by = worker_id[:120]
    job.locked_at = now
    job.heartbeat_at = now
    job.attempts += 1
    session.flush()
    return job


def cancel(session: Session, job_id: uuid.UUID, now: datetime) -> DiscoveryJob:
    job = session.get(DiscoveryJob, job_id)
    if job is None:
        raise NotFoundError("Job was not found.")
    if job.status is JobStatus.QUEUED:
        job.status = JobStatus.CANCELLED
        job.finished_at = now
    elif job.status is JobStatus.RUNNING:
        job.cancel_requested = True  # the worker stops before its next request
    else:
        raise ConflictError(f"A {job.status.value} job cannot be cancelled.")
    session.flush()
    return job


def retry(session: Session, job_id: uuid.UUID, *, requested_by: str) -> DiscoveryJob:
    job = session.get(DiscoveryJob, job_id)
    if job is None:
        raise NotFoundError("Job was not found.")
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.PARTIALLY_SUCCEEDED):
        raise ConflictError(f"A {job.status.value} job cannot be retried.")
    source = session.get_one(Source, job.source_id)
    return enqueue(
        session,
        source,
        requested_by=requested_by,
        trigger=JobTrigger.RETRY,
        dry_run=job.dry_run,
        max_pages=job.max_pages,
        retry_of_id=job.id,
    )


def recover_stale(session: Session, *, now: datetime, stale_after: timedelta) -> int:
    """Requeue (or fail) running jobs whose worker stopped sending heartbeats."""
    stale = session.scalars(
        select(DiscoveryJob)
        .where(
            DiscoveryJob.status == JobStatus.RUNNING,
            or_(
                DiscoveryJob.heartbeat_at.is_(None),
                DiscoveryJob.heartbeat_at < now - stale_after,
            ),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for job in stale:
        job.locked_by = None
        job.locked_at = None
        job.last_error = "worker stopped responding (stale heartbeat)"
        if job.cancel_requested or job.attempts >= job.max_attempts:
            job.status = JobStatus.CANCELLED if job.cancel_requested else JobStatus.FAILED
            job.finished_at = now
        else:
            job.status = JobStatus.QUEUED
            job.next_attempt_at = now + backoff(job.attempts)
    stale_runs(session, stale_after, now)
    session.flush()
    return len(stale)


# ------------------------------------------------------------------ execution
@dataclass
class _CancelProbe:
    """Called by the engine before every request: heartbeat + cancellation check."""

    session_factory: sessionmaker[Session]
    job_id: uuid.UUID
    stop_event: threading.Event
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    _last: float = float("-inf")
    _cancelled: bool = False

    def __call__(self) -> bool:
        if self._cancelled or self.stop_event.is_set():
            return True
        if self.clock() - self._last < HEARTBEAT_EVERY_SECONDS:
            return False
        self._last = self.clock()
        with self.session_factory() as session:
            job = session.get_one(DiscoveryJob, self.job_id)
            job.heartbeat_at = self.now()
            self._cancelled = job.cancel_requested
            session.commit()
        return self._cancelled


def execute(
    session_factory: sessionmaker[Session],
    job_id: uuid.UUID,
    *,
    service: DiscoveryService,
    stop_event: threading.Event | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> JobStatus:
    """Run a claimed job to completion and record its outcome."""
    with session_factory() as session:
        job = session.get_one(DiscoveryJob, job_id)
        slug = session.get_one(Source, job.source_id).slug
        dry_run, max_pages, requested_by = job.dry_run, job.max_pages, job.requested_by
    probe = _CancelProbe(session_factory, job_id, stop_event or threading.Event(), now=now)
    error: str | None = None
    permanent = False
    run_status: RunStatus | None = None
    try:
        outcome = service.run_source(
            slug,
            initiated_by=requested_by,
            dry_run=dry_run,
            max_pages=max_pages,
            job_id=job_id,
            is_cancelled=probe,
        )
        run_status = outcome.status
    except AppError as exc:  # not permitted, not found...: retrying cannot help
        error, permanent = exc.message, True
    except Exception as exc:  # noqa: BLE001 - recorded on the job; the worker keeps going
        error = f"{type(exc).__name__}: {exc}"
        logger.warning("discovery_job_error", job_id=str(job_id), error_type=type(exc).__name__)

    with session_factory() as session:
        job = session.get_one(DiscoveryJob, job_id, with_for_update=True)
        finished = now()
        status = _RUN_TO_JOB.get(run_status, JobStatus.FAILED) if run_status else JobStatus.FAILED
        if (
            probe.stop_event.is_set()
            and not job.cancel_requested
            and run_status is RunStatus.CANCELLED
        ):
            # Interrupted by a shutdown, not by a person: try again later.
            status, error = JobStatus.FAILED, "interrupted by scheduler shutdown"
        job.locked_by = None
        job.locked_at = None
        job.last_error = error[:2000] if error else None
        if status is JobStatus.FAILED and not permanent and job.attempts < job.max_attempts:
            job.status = JobStatus.QUEUED
            job.next_attempt_at = finished + backoff(job.attempts)
        else:
            job.status = status
            job.finished_at = finished
        session.commit()
        return job.status


def drain(
    session_factory: sessionmaker[Session],
    *,
    service: DiscoveryService,
    worker_id: str,
    max_running: int = 1,
    limit: int | None = None,
    stop_event: threading.Event | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Claim and run queued jobs one after another until none is due.

    Used by the scheduler and, explicitly, by an operator (``app.cli jobs work``).
    Returns the number of jobs executed.
    """
    stop_event = stop_event or threading.Event()
    executed = 0
    while not stop_event.is_set() and (limit is None or executed < limit):
        with session_factory() as session:
            job = claim(session, worker_id=worker_id, now=now(), max_running=max_running)
            job_id = job.id if job else None
            session.commit()
        if job_id is None:
            break
        execute(session_factory, job_id, service=service, stop_event=stop_event, now=now)
        executed += 1
    return executed


class Scheduler:
    """Polls for due work. Single process; concurrency is bounded by settings."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        service: DiscoveryService,
        *,
        worker_id: str | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not settings.scheduler_enabled:
            raise PolicyViolationError(
                "The discovery scheduler is disabled. Set EXAMPILOT_SCHEDULER_ENABLED=true "
                "to allow it, and enable discovery on individual sources."
            )
        self._settings = settings
        self._session_factory = session_factory
        self._service = service
        self._worker_id = worker_id or f"scheduler-{uuid.uuid4().hex[:8]}"
        self._now = now
        self.stop_event = threading.Event()

    def run_once(self) -> dict[str, int]:
        """One scheduling pass: recover stale jobs, enqueue due sources, run claimed jobs."""
        now = self._now()
        stale_after = timedelta(minutes=self._settings.scheduler_stale_after_minutes)
        with self._session_factory() as session:
            recovered = recover_stale(session, now=now, stale_after=stale_after)
            queued = enqueue_due(session, now)
            session.commit()
        executed = drain(
            self._session_factory,
            service=self._service,
            worker_id=self._worker_id,
            max_running=self._settings.scheduler_max_concurrent_jobs,
            stop_event=self.stop_event,
            now=self._now,
        )
        return {"recovered": recovered, "queued": queued, "executed": executed}

    def run_forever(self) -> None:
        logger.info("scheduler_started", worker_id=self._worker_id)
        while not self.stop_event.is_set():
            summary = self.run_once()
            if any(summary.values()):
                logger.info("scheduler_pass", **summary)
            self.stop_event.wait(self._settings.scheduler_poll_seconds)
        logger.info("scheduler_stopped", worker_id=self._worker_id)


def active_job_exists(session: Session, source_id: uuid.UUID) -> bool:
    return bool(
        session.scalar(
            select(
                exists().where(
                    and_(DiscoveryJob.source_id == source_id, DiscoveryJob.status.in_(list(ACTIVE)))
                )
            )
        )
    )
