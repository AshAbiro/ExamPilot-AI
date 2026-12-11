"""Phase 1.3: Rights-gated resource acquisition, versioning, quarantine, and job queue."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NoReturn

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, PolicyViolationError
from app.models.acquisition import AcquisitionJob, ResourceArtifact
from app.models.enums import (
    AcquisitionAttemptStatus,
    AcquisitionStatus,
    JobStatus,
    JobTrigger,
    PermissionStatus,
    ReviewStatus,
)
from app.models.resource import ResourceAcquisition, ResourceRecord, Source
from app.services.job_recovery import record_unexpected_job_error, recover_stale_jobs
from data_pipeline.acquisition.downloader import (
    AcquisitionDownloadResult,
    AcquisitionRequest,
    SafeAcquisitionFetcher,
    build_acquisition_client,
)
from data_pipeline.acquisition.policy import AcquisitionPolicy
from data_pipeline.acquisition.storage import ArtifactStorage
from data_pipeline.deduplication.checksums import sha256_bytes
from data_pipeline.validators.file_types import FileKind, validate_acquired_bytes

_GRANTED = frozenset({PermissionStatus.ALLOWED, PermissionStatus.CONDITIONAL})


@dataclass(frozen=True, slots=True)
class AcquisitionOutcome:
    resource_id: uuid.UUID
    acquisition_id: uuid.UUID
    status: str
    artifact_id: uuid.UUID | None = None
    content_checksum: str | None = None
    byte_size: int | None = None
    quarantined: bool = False
    reused_existing: bool = False
    error_code: str | None = None
    error_message: str | None = None


def acquisition_blockers(
    resource: ResourceRecord,
    *,
    require_download: bool = True,
    now: datetime | None = None,
) -> list[str]:
    """Return reasons a resource may not be acquired (empty list = allowed)."""
    now = now or datetime.now(UTC)
    blockers: list[str] = []
    if resource.verification_status in (
        ReviewStatus.RESTRICTED,
        ReviewStatus.REJECTED,
        ReviewStatus.ARCHIVED,
    ):
        blockers.append(f"resource status is '{resource.verification_status.value}'")
    elif require_download and resource.verification_status is not ReviewStatus.APPROVED:
        blockers.append("resource must be approved before remote acquisition")

    if resource.rights_expires_at is not None and resource.rights_expires_at <= now:
        blockers.append("resource rights have expired")
    if resource.storage_status not in _GRANTED:
        blockers.append(f"storage permission is '{resource.storage_status.value}'")

    if require_download:
        if resource.download_status not in _GRANTED:
            blockers.append(f"download permission is '{resource.download_status.value}'")
        source = resource.source
        if source.suspended_at is not None:
            blockers.append("source is suspended")
        if source.review_status is not ReviewStatus.APPROVED:
            blockers.append(f"source status is '{source.review_status.value}'")
        if not source.acquisition_allowed:
            blockers.append("source acquisition_allowed is false")
    return blockers


def _policy_from_settings(settings: Settings) -> AcquisitionPolicy:
    return AcquisitionPolicy(
        connect_timeout_seconds=settings.acquisition_connect_timeout_seconds,
        read_timeout_seconds=settings.acquisition_read_timeout_seconds,
        max_bytes=settings.acquisition_max_bytes,
        max_redirects=settings.acquisition_max_redirects,
    )


def _next_artifact_version(session: Session, resource_id: uuid.UUID) -> int:
    current_max = session.scalar(
        select(func.max(ResourceArtifact.version)).where(
            ResourceArtifact.resource_id == resource_id
        )
    )
    return int(current_max or 0) + 1


def _retire_current_artifact(session: Session, resource_id: uuid.UUID) -> None:
    current = session.scalars(
        select(ResourceArtifact).where(
            ResourceArtifact.resource_id == resource_id,
            ResourceArtifact.is_current.is_(True),
            ResourceArtifact.quarantined.is_(False),
        )
    ).all()
    for artifact in current:
        artifact.is_current = False


def _default_fetcher(
    settings: Settings, is_cancelled: Callable[[], bool]
) -> SafeAcquisitionFetcher:
    policy = _policy_from_settings(settings)
    client = build_acquisition_client(policy)
    return SafeAcquisitionFetcher(client=client, policy=policy, is_cancelled=is_cancelled)


def _record_failed_or_not_modified(
    session: Session,
    resource: ResourceRecord,
    dl: AcquisitionDownloadResult,
    *,
    initiated_by: str,
    started_at: datetime,
    completed_at: datetime,
) -> AcquisitionOutcome | None:
    if dl.outcome == "not_modified":
        audit = ResourceAcquisition(
            resource_id=resource.id,
            status=AcquisitionAttemptStatus.SKIPPED,
            requested_url=dl.requested_url,
            final_url=dl.final_url,
            http_status=304,
            robots_allowed=dl.robots_allowed,
            error_code="not_modified",
            error_message="remote resource unchanged (304 Not Modified)",
            initiated_by=initiated_by[:120],
            started_at=started_at,
            completed_at=completed_at,
        )
        session.add(audit)
        session.flush()
        current_art = session.scalars(
            select(ResourceArtifact).where(
                ResourceArtifact.resource_id == resource.id,
                ResourceArtifact.is_current.is_(True),
                ResourceArtifact.quarantined.is_(False),
            )
        ).first()
        return AcquisitionOutcome(
            resource_id=resource.id,
            acquisition_id=audit.id,
            status="not_modified",
            artifact_id=current_art.id if current_art else None,
            content_checksum=resource.content_checksum,
            reused_existing=True,
        )

    if dl.outcome in ("blocked", "failed", "cancelled"):
        attempt_status = (
            AcquisitionAttemptStatus.BLOCKED
            if dl.outcome == "blocked"
            else AcquisitionAttemptStatus.FAILED
        )
        audit = ResourceAcquisition(
            resource_id=resource.id,
            status=attempt_status,
            requested_url=dl.requested_url,
            final_url=dl.final_url,
            http_status=dl.http_status,
            robots_allowed=dl.robots_allowed,
            error_code=dl.error_code,
            error_message=dl.error_message,
            initiated_by=initiated_by[:120],
            started_at=started_at,
            completed_at=completed_at,
        )
        session.add(audit)
        if dl.outcome == "blocked":
            resource.acquisition_status = AcquisitionStatus.BLOCKED
        elif dl.outcome == "failed":
            resource.acquisition_status = AcquisitionStatus.FAILED
        session.flush()
        return AcquisitionOutcome(
            resource_id=resource.id,
            acquisition_id=audit.id,
            status=dl.outcome,
            error_code=dl.error_code,
            error_message=dl.error_message,
        )
    return None


def _quarantine_downloaded_payload(
    session: Session,
    storage: ArtifactStorage,
    resource: ResourceRecord,
    dl: AcquisitionDownloadResult,
    *,
    initiated_by: str,
    started_at: datetime,
    completed_at: datetime,
) -> AcquisitionOutcome:
    raw_bytes = dl.raw_bytes or b""
    q = storage.quarantine(
        raw_bytes,
        reference_id=str(resource.id),
        reason=dl.quarantine_reason or "invalid payload",
        content_type=dl.content_type,
    )
    audit = ResourceAcquisition(
        resource_id=resource.id,
        status=AcquisitionAttemptStatus.FAILED,
        requested_url=dl.requested_url,
        final_url=dl.final_url,
        http_status=dl.http_status,
        content_type=dl.content_type,
        byte_size=q.byte_size,
        content_checksum=q.sha256,
        storage_path=q.relative_path,
        robots_allowed=dl.robots_allowed,
        error_code="quarantined_invalid_file",
        error_message=q.reason,
        initiated_by=initiated_by[:120],
        started_at=started_at,
        completed_at=completed_at,
    )
    session.add(audit)
    session.flush()
    artifact = ResourceArtifact(
        resource_id=resource.id,
        acquisition_id=audit.id,
        version=_next_artifact_version(session, resource.id),
        content_checksum=q.sha256,
        byte_size=q.byte_size,
        file_kind=(dl.file_kind.value if dl.file_kind else "unknown"),
        mime_type=dl.content_type,
        storage_path=q.relative_path,
        quarantined=True,
        quarantine_reason=q.reason,
        is_current=False,
        source_etag=dl.etag,
        source_last_modified=dl.last_modified,
        provenance={"source_url": dl.final_url, "source_slug": resource.source.slug},
    )
    session.add(artifact)
    resource.acquisition_status = AcquisitionStatus.FAILED
    session.flush()
    return AcquisitionOutcome(
        resource_id=resource.id,
        acquisition_id=audit.id,
        status="quarantined",
        artifact_id=artifact.id,
        content_checksum=q.sha256,
        byte_size=q.byte_size,
        quarantined=True,
        error_code="quarantined_invalid_file",
        error_message=q.reason,
    )


def _record_rights_block(
    session: Session,
    resource: ResourceRecord,
    blockers: list[str],
    *,
    initiated_by: str,
    now: datetime,
) -> NoReturn:
    """Audit a rights-blocked attempt, mark the resource BLOCKED and refuse."""
    session.add(
        ResourceAcquisition(
            resource_id=resource.id,
            status=AcquisitionAttemptStatus.BLOCKED,
            requested_url=resource.source_url,
            error_code="rights_blocked",
            error_message="; ".join(blockers),
            initiated_by=initiated_by[:120],
            started_at=now,
            completed_at=now,
        )
    )
    resource.acquisition_status = AcquisitionStatus.BLOCKED
    # A refusal is itself an auditable event: commit it so the error response
    # (which rolls back the request's session) does not erase the record.
    session.commit()
    raise PolicyViolationError("Acquisition blocked: " + "; ".join(blockers) + ".")


def _record_duplicate_content(
    session: Session,
    resource: ResourceRecord,
    dl: AcquisitionDownloadResult,
    raw_bytes: bytes,
    checksum: str,
    *,
    initiated_by: str,
    started_at: datetime,
    completed_at: datetime,
) -> AcquisitionOutcome | None:
    """Flag and audit content already stored for another resource (None if not a duplicate)."""
    existing_owner = session.scalars(
        select(ResourceRecord).where(
            ResourceRecord.content_checksum == checksum,
            ResourceRecord.id != resource.id,
        )
    ).first()
    if existing_owner is None:
        return None
    if resource.possible_duplicate_of_id is None:
        resource.possible_duplicate_of_id = existing_owner.id
    audit = ResourceAcquisition(
        resource_id=resource.id,
        status=AcquisitionAttemptStatus.SKIPPED,
        requested_url=dl.requested_url,
        final_url=dl.final_url,
        http_status=dl.http_status,
        content_type=dl.content_type,
        byte_size=len(raw_bytes),
        content_checksum=checksum,
        robots_allowed=dl.robots_allowed,
        error_code="duplicate_content",
        error_message=f"identical content already stored for resource {existing_owner.id}",
        initiated_by=initiated_by[:120],
        started_at=started_at,
        completed_at=completed_at,
    )
    session.add(audit)
    session.flush()
    return AcquisitionOutcome(
        resource_id=resource.id,
        acquisition_id=audit.id,
        status="duplicate",
        content_checksum=checksum,
        byte_size=len(raw_bytes),
        error_code="duplicate_content",
        error_message=audit.error_message,
    )


def _download(
    resource: ResourceRecord,
    settings: Settings,
    fetcher: SafeAcquisitionFetcher | None,
    *,
    force_refresh: bool,
) -> AcquisitionDownloadResult:
    """Fetch the resource URL through the safe fetcher, restricted to the source's domains."""
    source: Source = resource.source
    approved_domains = tuple(source.approved_domains) or (
        source.base_url.split("://", 1)[1].split("/", 1)[0],
    )
    req = AcquisitionRequest(
        resource_id=str(resource.id),
        url=resource.source_url,
        approved_domains=approved_domains,
        etag=None if force_refresh else resource.http_etag,
        last_modified=None if force_refresh else resource.http_last_modified,
        max_bytes=settings.acquisition_max_bytes,
    )
    own_fetcher = fetcher is None
    active_fetcher = fetcher or _default_fetcher(settings, lambda: False)
    try:
        return active_fetcher.download(req)
    finally:
        if own_fetcher:
            active_fetcher.client.close()


def acquire_resource(
    session: Session,
    storage: ArtifactStorage,
    resource_id: uuid.UUID,
    *,
    initiated_by: str,
    settings: Settings,
    fetcher: SafeAcquisitionFetcher | None = None,
    force_refresh: bool = False,
    now: datetime | None = None,
) -> AcquisitionOutcome:
    """Acquire a remote resource if and only if rights and safety checks pass."""
    now = now or datetime.now(UTC)
    resource = session.get(ResourceRecord, resource_id)
    if resource is None:
        raise NotFoundError("Resource was not found.")

    blockers = acquisition_blockers(resource, require_download=True, now=now)
    if blockers:
        _record_rights_block(session, resource, blockers, initiated_by=initiated_by, now=now)

    started_at = datetime.now(UTC)
    dl = _download(resource, settings, fetcher, force_refresh=force_refresh)
    completed_at = datetime.now(UTC)

    early = _record_failed_or_not_modified(
        session,
        resource,
        dl,
        initiated_by=initiated_by,
        started_at=started_at,
        completed_at=completed_at,
    )
    if early is not None:
        return early

    if dl.outcome == "quarantined":
        return _quarantine_downloaded_payload(
            session,
            storage,
            resource,
            dl,
            initiated_by=initiated_by,
            started_at=started_at,
            completed_at=completed_at,
        )

    raw_bytes = dl.raw_bytes or b""
    checksum = dl.content_checksum or sha256_bytes(raw_bytes)
    duplicate = _record_duplicate_content(
        session,
        resource,
        dl,
        raw_bytes,
        checksum,
        initiated_by=initiated_by,
        started_at=started_at,
        completed_at=completed_at,
    )
    if duplicate is not None:
        return duplicate

    file_kind = dl.file_kind or FileKind.UNKNOWN
    stored = storage.store_verified(raw_bytes, file_kind=file_kind, expected_sha256=checksum)
    existing_current = session.scalars(
        select(ResourceArtifact).where(
            ResourceArtifact.resource_id == resource.id,
            ResourceArtifact.is_current.is_(True),
            ResourceArtifact.quarantined.is_(False),
        )
    ).first()

    audit = ResourceAcquisition(
        resource_id=resource.id,
        status=AcquisitionAttemptStatus.SUCCEEDED,
        requested_url=dl.requested_url,
        final_url=dl.final_url,
        http_status=dl.http_status,
        content_type=dl.content_type,
        byte_size=stored.byte_size,
        content_checksum=stored.sha256,
        storage_path=stored.relative_path,
        robots_allowed=dl.robots_allowed,
        initiated_by=initiated_by[:120],
        started_at=started_at,
        completed_at=completed_at,
    )
    session.add(audit)
    session.flush()

    if existing_current is not None and existing_current.content_checksum == stored.sha256:
        existing_current.verified_integrity_at = completed_at
        existing_current.source_etag = dl.etag
        existing_current.source_last_modified = dl.last_modified
        artifact = existing_current
        reused = True
    else:
        _retire_current_artifact(session, resource.id)
        artifact = ResourceArtifact(
            resource_id=resource.id,
            acquisition_id=audit.id,
            version=_next_artifact_version(session, resource.id),
            content_checksum=stored.sha256,
            byte_size=stored.byte_size,
            file_kind=file_kind.value,
            mime_type=dl.content_type,
            storage_path=stored.relative_path,
            quarantined=False,
            is_current=True,
            verified_integrity_at=completed_at,
            source_etag=dl.etag,
            source_last_modified=dl.last_modified,
            provenance={
                "source_url": dl.final_url,
                "source_slug": resource.source.slug,
                "publisher": resource.source.organization,
            },
        )
        session.add(artifact)
        reused = False

    resource.acquisition_status = AcquisitionStatus.ACQUIRED
    resource.content_checksum = stored.sha256
    resource.retrieval_date = completed_at.date()
    resource.final_url = dl.final_url
    resource.http_status = dl.http_status
    resource.http_etag = dl.etag
    resource.http_last_modified = dl.last_modified
    if dl.content_type:
        resource.content_type = dl.content_type
    session.flush()

    return AcquisitionOutcome(
        resource_id=resource.id,
        acquisition_id=audit.id,
        status="succeeded",
        artifact_id=artifact.id,
        content_checksum=stored.sha256,
        byte_size=stored.byte_size,
        reused_existing=reused,
    )


def ingest_manual_upload(
    session: Session,
    storage: ArtifactStorage,
    resource_id: uuid.UUID,
    *,
    data: bytes,
    declared_content_type: str | None,
    initiated_by: str,
    settings: Settings,
    now: datetime | None = None,
) -> AcquisitionOutcome:
    """Ingest a manually uploaded file for an authorized resource."""
    now = now or datetime.now(UTC)
    resource = session.get(ResourceRecord, resource_id)
    if resource is None:
        raise NotFoundError("Resource was not found.")
    blockers = acquisition_blockers(resource, require_download=False, now=now)
    if blockers:
        raise PolicyViolationError("Upload blocked: " + "; ".join(blockers) + ".")
    if len(data) > settings.acquisition_max_bytes:
        raise PolicyViolationError("Uploaded file exceeds maximum allowed size.")

    policy = _policy_from_settings(settings)
    verdict = validate_acquired_bytes(
        data,
        declared_content_type,
        policy.allowed_file_kinds,
        max_uncompressed_bytes=policy.max_uncompressed_bytes,
    )
    checksum = sha256_bytes(data)
    if not verdict.accepted:
        q = storage.quarantine(
            data,
            reference_id=str(resource.id),
            reason=verdict.reason or "invalid upload",
            content_type=declared_content_type,
        )
        audit = ResourceAcquisition(
            resource_id=resource.id,
            status=AcquisitionAttemptStatus.FAILED,
            requested_url=resource.source_url,
            content_type=declared_content_type,
            byte_size=q.byte_size,
            content_checksum=q.sha256,
            storage_path=q.relative_path,
            error_code="quarantined_invalid_file",
            error_message=q.reason,
            initiated_by=initiated_by[:120],
            started_at=now,
            completed_at=now,
        )
        session.add(audit)
        session.flush()
        artifact = ResourceArtifact(
            resource_id=resource.id,
            acquisition_id=audit.id,
            version=_next_artifact_version(session, resource.id),
            content_checksum=q.sha256,
            byte_size=q.byte_size,
            file_kind=verdict.sniffed.value,
            mime_type=declared_content_type,
            storage_path=q.relative_path,
            quarantined=True,
            quarantine_reason=q.reason,
            is_current=False,
            provenance={"upload": True, "source_slug": resource.source.slug},
        )
        session.add(artifact)
        resource.acquisition_status = AcquisitionStatus.FAILED
        session.flush()
        return AcquisitionOutcome(
            resource_id=resource.id,
            acquisition_id=audit.id,
            status="quarantined",
            artifact_id=artifact.id,
            content_checksum=q.sha256,
            byte_size=q.byte_size,
            quarantined=True,
            error_code="quarantined_invalid_file",
            error_message=q.reason,
        )

    existing_owner = session.scalars(
        select(ResourceRecord).where(
            ResourceRecord.content_checksum == checksum,
            ResourceRecord.id != resource.id,
        )
    ).first()
    if existing_owner is not None:
        raise ConflictError(f"Content matches existing resource '{existing_owner.id}'.")

    stored = storage.store_verified(data, file_kind=verdict.sniffed, expected_sha256=checksum)
    _retire_current_artifact(session, resource.id)
    audit = ResourceAcquisition(
        resource_id=resource.id,
        status=AcquisitionAttemptStatus.SUCCEEDED,
        requested_url=resource.source_url,
        content_type=declared_content_type,
        byte_size=stored.byte_size,
        content_checksum=stored.sha256,
        storage_path=stored.relative_path,
        initiated_by=initiated_by[:120],
        started_at=now,
        completed_at=now,
    )
    session.add(audit)
    session.flush()
    artifact = ResourceArtifact(
        resource_id=resource.id,
        acquisition_id=audit.id,
        version=_next_artifact_version(session, resource.id),
        content_checksum=stored.sha256,
        byte_size=stored.byte_size,
        file_kind=verdict.sniffed.value,
        mime_type=declared_content_type,
        storage_path=stored.relative_path,
        quarantined=False,
        is_current=True,
        verified_integrity_at=now,
        provenance={"upload": True, "source_slug": resource.source.slug},
    )
    session.add(artifact)
    resource.acquisition_status = AcquisitionStatus.ACQUIRED
    resource.content_checksum = stored.sha256
    resource.retrieval_date = now.date()
    if declared_content_type:
        resource.content_type = declared_content_type
    session.flush()
    return AcquisitionOutcome(
        resource_id=resource.id,
        acquisition_id=audit.id,
        status="succeeded",
        artifact_id=artifact.id,
        content_checksum=stored.sha256,
        byte_size=stored.byte_size,
        reused_existing=stored.reused_existing,
    )


def verify_resource_artifact(
    session: Session, storage: ArtifactStorage, resource_id: uuid.UUID
) -> dict[str, Any]:
    artifact = session.scalars(
        select(ResourceArtifact).where(
            ResourceArtifact.resource_id == resource_id,
            ResourceArtifact.is_current.is_(True),
            ResourceArtifact.quarantined.is_(False),
        )
    ).first()
    if artifact is None:
        raise NotFoundError("No current acquired artifact exists for this resource.")
    ok = storage.verify_integrity(artifact.storage_path, artifact.content_checksum)
    if ok:
        artifact.verified_integrity_at = datetime.now(UTC)
        session.flush()
    return {
        "resource_id": str(resource_id),
        "artifact_id": str(artifact.id),
        "version": artifact.version,
        "content_checksum": artifact.content_checksum,
        "integrity_ok": ok,
    }


# ------------------------------------------------------------------ job queue
def enqueue_acquisition(
    session: Session,
    resource: ResourceRecord,
    *,
    requested_by: str,
    trigger: JobTrigger = JobTrigger.MANUAL,
    force_refresh: bool = False,
    retry_of_id: uuid.UUID | None = None,
) -> AcquisitionJob:
    if not requested_by.strip():
        raise PolicyViolationError("A requester identifier is required.")
    blockers = acquisition_blockers(resource, require_download=True)
    if blockers:
        raise PolicyViolationError("Acquisition blocked: " + "; ".join(blockers) + ".")
    job = AcquisitionJob(
        resource_id=resource.id,
        trigger=trigger,
        force_refresh=force_refresh,
        requested_by=requested_by.strip()[:120],
        retry_of_id=retry_of_id,
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
    except IntegrityError as exc:
        raise ConflictError("Resource already has a queued or running acquisition job.") from exc
    return job


def cancel_acquisition_job(session: Session, job_id: uuid.UUID) -> AcquisitionJob:
    job = session.get(AcquisitionJob, job_id)
    if job is None:
        raise NotFoundError("Acquisition job was not found.")
    if job.status is JobStatus.QUEUED:
        job.status = JobStatus.CANCELLED
        job.cancel_requested = True
        job.finished_at = datetime.now(UTC)
    elif job.status is JobStatus.RUNNING:
        job.cancel_requested = True
    else:
        raise ConflictError(f"Job is already finished ({job.status.value}).")
    session.flush()
    return job


def retry_acquisition_job(
    session: Session, job_id: uuid.UUID, *, requested_by: str
) -> AcquisitionJob:
    prior = session.get(AcquisitionJob, job_id)
    if prior is None:
        raise NotFoundError("Acquisition job was not found.")
    if prior.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        raise ConflictError("Only finished acquisition jobs can be retried.")
    resource = session.get(ResourceRecord, prior.resource_id)
    if resource is None:
        raise NotFoundError("Resource was not found.")
    return enqueue_acquisition(
        session,
        resource,
        requested_by=requested_by,
        trigger=JobTrigger.RETRY,
        force_refresh=prior.force_refresh,
        retry_of_id=prior.id,
    )


def _finalize_job_outcome(
    work_session: Session, job_id: uuid.UUID, outcome: AcquisitionOutcome
) -> None:
    work_job = work_session.get(AcquisitionJob, job_id)
    if work_job is None:
        return
    finished = datetime.now(UTC)
    if outcome.status in ("succeeded", "not_modified", "duplicate"):
        work_job.status = JobStatus.SUCCEEDED
        work_job.finished_at = finished
    elif outcome.status == "cancelled":
        work_job.status = JobStatus.CANCELLED
        work_job.finished_at = finished
    elif work_job.attempts < work_job.max_attempts and outcome.status == "failed":
        work_job.status = JobStatus.QUEUED
        work_job.locked_by = None
        work_job.locked_at = None
        work_job.next_attempt_at = finished + timedelta(minutes=min(60, 2**work_job.attempts))
        work_job.last_error = outcome.error_message
    else:
        work_job.status = JobStatus.FAILED
        work_job.finished_at = finished
        work_job.last_error = outcome.error_message


def drain_acquisition_jobs(
    factory: sessionmaker[Session],
    *,
    storage: ArtifactStorage,
    settings: Settings,
    worker_id: str,
    limit: int = 10,
    fetcher_factory: Callable[[Callable[[], bool]], SafeAcquisitionFetcher] | None = None,
    stale_after: timedelta = timedelta(minutes=30),
) -> int:
    with factory() as recovery:
        recover_stale_jobs(recovery, AcquisitionJob, now=datetime.now(UTC), stale_after=stale_after)
        recovery.commit()
    executed = 0
    for _ in range(limit):
        now = datetime.now(UTC)
        with factory() as session:
            job = session.scalars(
                select(AcquisitionJob)
                .where(
                    AcquisitionJob.status == JobStatus.QUEUED,
                    (AcquisitionJob.next_attempt_at.is_(None))
                    | (AcquisitionJob.next_attempt_at <= now),
                )
                .order_by(AcquisitionJob.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).first()
            if job is None:
                break
            job.status = JobStatus.RUNNING
            job.locked_by = worker_id[:120]
            job.locked_at = now
            job.heartbeat_at = now
            job.attempts += 1
            job_id = job.id
            resource_id = job.resource_id
            force_refresh = job.force_refresh
            requested_by = job.requested_by
            session.commit()

        def _is_cancelled(jid: uuid.UUID = job_id) -> bool:
            with factory() as check_session:
                current = check_session.get(AcquisitionJob, jid)
                return bool(current and current.cancel_requested)

        fetcher = fetcher_factory(_is_cancelled) if fetcher_factory else None
        try:
            with factory() as work_session:
                outcome = acquire_resource(
                    work_session,
                    storage,
                    resource_id,
                    initiated_by=requested_by,
                    settings=settings,
                    fetcher=fetcher,
                    force_refresh=force_refresh,
                )
                _finalize_job_outcome(work_session, job_id, outcome)
                work_session.commit()
        except PolicyViolationError as exc:
            with factory() as err_session:
                err_job = err_session.get(AcquisitionJob, job_id)
                if err_job is not None:
                    err_job.status = JobStatus.FAILED
                    err_job.finished_at = datetime.now(UTC)
                    err_job.last_error = str(exc)
                err_session.commit()
        except Exception as exc:  # noqa: BLE001 - any crash must not strand the job as RUNNING
            record_unexpected_job_error(factory, AcquisitionJob, job_id, exc)
        executed += 1
    return executed
