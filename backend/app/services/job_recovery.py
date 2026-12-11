"""Recovery for the acquisition and processing job queues.

A job that a worker claimed but never finished (crash, kill, unexpected error)
must not stay RUNNING: the one-active-job-per-resource index would then block
that resource forever. Such jobs are requeued with backoff, or failed once
their attempts are used up (cancelled if cancellation was requested).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.acquisition import AcquisitionJob, ProcessingJob
from app.models.enums import JobStatus


def _requeue_or_fail(job: AcquisitionJob | ProcessingJob, now: datetime, error: str) -> None:
    """Return a job that did not finish to the queue, or fail it when attempts are used up."""
    job.locked_by = None
    job.locked_at = None
    job.last_error = error[:2000]
    if job.cancel_requested:
        job.status = JobStatus.CANCELLED
        job.finished_at = now
    elif job.attempts >= job.max_attempts:
        job.status = JobStatus.FAILED
        job.finished_at = now
    else:
        job.status = JobStatus.QUEUED
        job.next_attempt_at = now + timedelta(minutes=min(60, 2**job.attempts))


def recover_stale_jobs(
    session: Session,
    model: type[AcquisitionJob] | type[ProcessingJob],
    *,
    now: datetime,
    stale_after: timedelta,
) -> int:
    """Requeue (or fail) RUNNING jobs whose worker stopped before finishing.

    Without this, a crashed worker would leave the job RUNNING forever, and the
    one-active-job-per-resource index would block that resource permanently.
    """
    stale = session.scalars(
        select(model)
        .where(
            model.status == JobStatus.RUNNING,
            or_(model.locked_at.is_(None), model.locked_at < now - stale_after),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for job in stale:
        _requeue_or_fail(job, now, "worker stopped before finishing (stale lock)")
    session.flush()
    return len(stale)


def record_unexpected_job_error(
    factory: sessionmaker[Session],
    model: type[AcquisitionJob] | type[ProcessingJob],
    job_id: uuid.UUID,
    exc: Exception,
) -> None:
    with factory() as err_session:
        job = err_session.get(model, job_id)
        if job is not None:
            _requeue_or_fail(job, datetime.now(UTC), f"{type(exc).__name__}: {exc}")
        err_session.commit()
