"""Phase 1.4: Rights-gated, incremental document preprocessing & segmentation service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ConflictError, NotFoundError, PolicyViolationError
from app.models.acquisition import (
    DocumentSegment,
    ProcessedDocument,
    ProcessingJob,
    ResourceArtifact,
)
from app.models.enums import (
    ContentLanguage,
    ContentOrigin,
    JobStatus,
    PermissionStatus,
    ProcessingStatus,
    ReviewStatus,
    SegmentKind,
)
from app.models.resource import ResourceRecord
from app.services.job_recovery import record_unexpected_job_error, recover_stale_jobs
from data_pipeline.acquisition.storage import ArtifactStorage
from data_pipeline.extractors.base import ExtractionError, OcrHook, TranscriptionHook
from data_pipeline.extractors.pipeline import PROCESSOR_VERSION, preprocess_bytes
from data_pipeline.validators.file_types import FileKind

_GRANTED = frozenset({PermissionStatus.ALLOWED, PermissionStatus.CONDITIONAL})


@dataclass(frozen=True, slots=True)
class ProcessingOutcome:
    resource_id: uuid.UUID
    document_id: uuid.UUID
    status: ProcessingStatus
    segment_count: int
    skipped_unchanged: bool = False
    needs_ocr: bool = False
    quality_score: float = 0.0
    error_code: str | None = None
    error_message: str | None = None


def processing_blockers(resource: ResourceRecord, *, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(UTC)
    blockers: list[str] = []
    if resource.verification_status in (
        ReviewStatus.RESTRICTED,
        ReviewStatus.REJECTED,
        ReviewStatus.ARCHIVED,
    ):
        blockers.append(f"resource status is '{resource.verification_status.value}'")
    if resource.rights_expires_at is not None and resource.rights_expires_at <= now:
        blockers.append("resource rights have expired")
    if resource.internal_processing_status not in _GRANTED:
        blockers.append(
            f"internal_processing permission is '{resource.internal_processing_status.value}'"
        )
    return blockers


def process_resource(
    session: Session,
    storage: ArtifactStorage,
    resource_id: uuid.UUID,
    *,
    initiated_by: str,
    force: bool = False,
    ocr_hook: OcrHook | None = None,
    transcription_hook: TranscriptionHook | None = None,
    now: datetime | None = None,
) -> ProcessingOutcome:
    now = now or datetime.now(UTC)
    resource = session.get(ResourceRecord, resource_id)
    if resource is None:
        raise NotFoundError("Resource was not found.")
    blockers = processing_blockers(resource, now=now)
    if blockers:
        raise PolicyViolationError("Processing blocked: " + "; ".join(blockers) + ".")

    artifact = session.scalars(
        select(ResourceArtifact).where(
            ResourceArtifact.resource_id == resource.id,
            ResourceArtifact.is_current.is_(True),
            ResourceArtifact.quarantined.is_(False),
        )
    ).first()
    if artifact is None:
        raise NotFoundError("No verified acquired artifact found for this resource.")

    existing = session.scalars(
        select(ProcessedDocument).where(
            ProcessedDocument.resource_id == resource.id,
            ProcessedDocument.is_current.is_(True),
            ProcessedDocument.status.in_([ProcessingStatus.SUCCEEDED, ProcessingStatus.NEEDS_OCR]),
        )
    ).first()
    if (
        not force
        and existing is not None
        and existing.content_checksum == artifact.content_checksum
        and existing.processing_version == PROCESSOR_VERSION
    ):
        return ProcessingOutcome(
            resource_id=resource.id,
            document_id=existing.id,
            status=existing.status,
            segment_count=len(existing.segments),
            skipped_unchanged=True,
            needs_ocr=existing.needs_ocr,
            quality_score=existing.quality_score,
        )

    raw_bytes = storage.read_verified(artifact.storage_path, artifact.content_checksum)
    try:
        file_kind = FileKind(artifact.file_kind)
    except ValueError as exc:
        raise PolicyViolationError(f"Unsupported artifact kind '{artifact.file_kind}'.") from exc

    lang_hints = (
        (resource.language.value,)
        if resource.language not in (ContentLanguage.UNKNOWN, ContentLanguage.OTHER)
        else ()
    )
    license_id = resource.license.identifier if resource.license else None

    try:
        result = preprocess_bytes(
            raw_bytes,
            file_kind=file_kind,
            resource_id=str(resource.id),
            source_url=resource.source_url,
            publisher=resource.source.organization,
            license_identifier=license_id,
            language_hints=lang_hints,
            ocr_hook=ocr_hook,
            transcription_hook=transcription_hook,
        )
    except ExtractionError as exc:
        failed_doc = ProcessedDocument(
            resource_id=resource.id,
            artifact_id=artifact.id,
            processing_version=PROCESSOR_VERSION,
            status=ProcessingStatus.FAILED,
            content_origin=ContentOrigin.EXTRACTED,
            extractor_name="failed",
            content_checksum=artifact.content_checksum,
            error_code=exc.code,
            error_message=str(exc),
            is_current=False,
            provenance={
                "resource_id": str(resource.id),
                "source_url": resource.source_url,
                "initiated_by": initiated_by[:120],
            },
            processed_at=now,
        )
        session.add(failed_doc)
        session.flush()
        return ProcessingOutcome(
            resource_id=resource.id,
            document_id=failed_doc.id,
            status=ProcessingStatus.FAILED,
            segment_count=0,
            error_code=exc.code,
            error_message=str(exc),
        )

    if existing is not None:
        existing.is_current = False
        session.flush()

    doc_status = ProcessingStatus.NEEDS_OCR if result.needs_ocr else ProcessingStatus.SUCCEEDED
    lang_enum = (
        ContentLanguage(result.language)
        if result.language in {m.value for m in ContentLanguage}
        else ContentLanguage.UNKNOWN
    )
    doc = ProcessedDocument(
        resource_id=resource.id,
        artifact_id=artifact.id,
        processing_version=result.provenance.processing_version,
        status=doc_status,
        content_origin=ContentOrigin.EXTRACTED,
        extractor_name=result.extractor_name,
        content_checksum=result.provenance.content_checksum,
        text_checksum=result.text_checksum,
        shingle_fingerprint=result.shingle_fingerprint,
        language=lang_enum,
        page_count=result.page_count,
        word_count=result.quality.word_count,
        char_count=result.quality.char_count,
        bangla_char_ratio=result.quality.bangla_ratio,
        quality_score=result.quality.score,
        quality_flags=list(result.quality.flags),
        needs_ocr=result.needs_ocr,
        is_scanned=result.is_scanned,
        extracted_text=result.extracted_text,
        structured_metadata={
            **result.structured_metadata,
            "title": result.title,
            "alpha_ratio": result.quality.alpha_ratio,
            "duplicate_line_ratio": result.quality.duplicate_line_ratio,
        },
        provenance={
            "resource_id": result.provenance.resource_id,
            "source_url": result.provenance.source_url,
            "publisher": result.provenance.publisher,
            "license_identifier": result.provenance.license_identifier,
            "content_checksum": result.provenance.content_checksum,
            "processing_version": result.provenance.processing_version,
            "extracted_at": result.provenance.extracted_at.isoformat(),
            "initiated_by": initiated_by[:120],
        },
        is_current=True,
        processed_at=now,
    )
    session.add(doc)
    session.flush()

    for seg in result.segments:
        seg_lang = (
            ContentLanguage(seg.language)
            if seg.language in {m.value for m in ContentLanguage}
            else ContentLanguage.UNKNOWN
        )
        session.add(
            DocumentSegment(
                document_id=doc.id,
                position=seg.position,
                segment_type=SegmentKind(seg.segment_type.value),
                heading=seg.heading,
                page_number=seg.page_number,
                language=seg_lang,
                content=seg.content,
                normalized_content=seg.normalized_content,
                content_checksum=seg.content_checksum,
                metadata_json=seg.metadata,
            )
        )
    session.flush()
    return ProcessingOutcome(
        resource_id=resource.id,
        document_id=doc.id,
        status=doc_status,
        segment_count=len(result.segments),
        needs_ocr=result.needs_ocr,
        quality_score=result.quality.score,
    )


def enqueue_processing(
    session: Session,
    resource: ResourceRecord,
    *,
    requested_by: str,
    force: bool = False,
) -> ProcessingJob:
    blockers = processing_blockers(resource)
    if blockers:
        raise PolicyViolationError("Processing blocked: " + "; ".join(blockers) + ".")
    artifact = session.scalars(
        select(ResourceArtifact).where(
            ResourceArtifact.resource_id == resource.id,
            ResourceArtifact.is_current.is_(True),
            ResourceArtifact.quarantined.is_(False),
        )
    ).first()
    if artifact is None:
        raise NotFoundError("No verified acquired artifact found for this resource.")
    job = ProcessingJob(
        resource_id=resource.id,
        artifact_id=artifact.id,
        processor_version=PROCESSOR_VERSION,
        force=force,
        requested_by=requested_by.strip()[:120],
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
    except IntegrityError as exc:
        raise ConflictError("Resource already has a queued or running processing job.") from exc
    return job


def drain_processing_jobs(
    factory: sessionmaker[Session],
    *,
    storage: ArtifactStorage,
    worker_id: str,
    limit: int = 10,
    stale_after: timedelta = timedelta(minutes=30),
) -> int:
    with factory() as recovery:
        recover_stale_jobs(recovery, ProcessingJob, now=datetime.now(UTC), stale_after=stale_after)
        recovery.commit()
    executed = 0
    for _ in range(limit):
        now = datetime.now(UTC)
        with factory() as session:
            job = session.scalars(
                select(ProcessingJob)
                .where(
                    ProcessingJob.status == JobStatus.QUEUED,
                    (ProcessingJob.next_attempt_at.is_(None))
                    | (ProcessingJob.next_attempt_at <= now),
                )
                .order_by(ProcessingJob.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).first()
            if job is None:
                break
            job.status = JobStatus.RUNNING
            job.locked_by = worker_id[:120]
            job.locked_at = now
            job.attempts += 1
            job_id = job.id
            resource_id = job.resource_id
            force = job.force
            requested_by = job.requested_by
            session.commit()

        try:
            with factory() as work_session:
                outcome = process_resource(
                    work_session,
                    storage,
                    resource_id,
                    initiated_by=requested_by,
                    force=force,
                )
                work_job = work_session.get(ProcessingJob, job_id)
                if work_job is not None:
                    work_job.finished_at = datetime.now(UTC)
                    if outcome.status in (ProcessingStatus.SUCCEEDED, ProcessingStatus.NEEDS_OCR):
                        work_job.status = JobStatus.SUCCEEDED
                    else:
                        work_job.status = JobStatus.FAILED
                        work_job.last_error = outcome.error_message
                work_session.commit()
        except (PolicyViolationError, NotFoundError) as exc:
            with factory() as err_session:
                err_job = err_session.get(ProcessingJob, job_id)
                if err_job is not None:
                    err_job.status = JobStatus.FAILED
                    err_job.finished_at = datetime.now(UTC)
                    err_job.last_error = str(exc)
                err_session.commit()
        except Exception as exc:  # noqa: BLE001 - any crash must not strand the job as RUNNING
            record_unexpected_job_error(factory, ProcessingJob, job_id, exc)
        executed += 1
    return executed
