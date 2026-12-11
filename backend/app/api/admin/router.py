"""/api/v1/admin: authenticated, role-checked administration of discovery and rights.

Roles: viewer (read), reviewer (rights and review decisions), operator
(discovery jobs and source state), admin (all). Discovery itself runs in the
job worker (``python -m app.cli jobs work`` or the scheduler); these endpoints
only queue jobs, so no request ever waits on third-party websites.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status

from app.api.admin.content import router as content_router
from app.api.admin.deps import Operator, Reviewer, Viewer
from app.api.admin.generation import router as generation_router
from app.api.admin.staff import router as staff_router
from app.api.admin.writing import router as writing_router
from app.api.deps import PageParamsDep, SessionDep, SettingsDep
from app.core.errors import PolicyViolationError
from app.models.acquisition import AcquisitionJob, ProcessedDocument, ResourceArtifact
from app.models.enums import (
    ChangeStatus,
    JobStatus,
    PermissionStatus,
    ResourceCategory,
    ReviewStatus,
    RunStatus,
    SourceCategory,
)
from app.models.exam import SLUG_PATTERN
from app.schemas.admin import (
    AcquisitionJobOut,
    AcquisitionOutcomeOut,
    AdminIdentity,
    AdminResource,
    AdminResourceDetail,
    AdminSource,
    AdminSourceDetail,
    ArtifactOut,
    ChangeOut,
    ChangeReview,
    DiscoveryStats,
    EvidenceCreate,
    EvidenceOut,
    JobCreate,
    JobOut,
    ManualUploadRequest,
    PermissionChangeOut,
    PermissionUpdate,
    ProcessedDocumentOut,
    ProcessingOutcomeOut,
    QualityReport,
    QuarantineRequest,
    RegistrationOut,
    ReviewRequest,
    RunDetail,
    RunOut,
    SuspendRequest,
)
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.services import (
    acquisition_service,
    admin_service,
    processing_service,
    rights_service,
    scheduler,
)
from app.services.discovery_service import DiscoveryService
from app.services.resource_policy import apply_review_decision
from data_pipeline.acquisition.storage import ArtifactStorage
from data_pipeline.discovery.imports import ImportRow

router = APIRouter(prefix="/admin", tags=["admin"], responses=ERROR_RESPONSES)

Slug = Annotated[str, Path(pattern=SLUG_PATTERN, max_length=80)]
SlugQuery = Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=80)]
SearchQuery = Annotated[str | None, Query(min_length=2, max_length=100)]


@router.get("/me", response_model=AdminIdentity)
def me(principal: Viewer) -> AdminIdentity:
    return AdminIdentity(name=principal.name, role=principal.role)


@router.get("/stats", response_model=DiscoveryStats)
def get_stats(_: Viewer, session: SessionDep) -> DiscoveryStats:
    return admin_service.stats(session)


# ------------------------------------------------------------------ sources
@router.get("/sources", response_model=Page[AdminSource])
def list_sources(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    category: SourceCategory | None = None,
    discovery_enabled: bool | None = None,
    configured: bool | None = None,
    q: SearchQuery = None,
) -> Page[AdminSource]:
    return admin_service.list_sources(
        session,
        page_params,
        category=category,
        discovery_enabled=discovery_enabled,
        configured=configured,
        query=q,
    )


@router.get("/sources/{slug}", response_model=AdminSourceDetail, responses=NOT_FOUND_RESPONSE)
def get_source(_: Viewer, session: SessionDep, slug: Slug) -> AdminSourceDetail:
    return admin_service.source_detail(session, slug)


@router.get("/sources/{slug}/quality", response_model=QualityReport)
def get_source_quality(_: Viewer, session: SessionDep, slug: Slug) -> QualityReport:
    return admin_service.source_quality(session, slug)


@router.post("/sources/{slug}/discovery/enable", response_model=AdminSourceDetail)
def enable_discovery(principal: Operator, session: SessionDep, slug: Slug) -> AdminSourceDetail:
    source = admin_service.get_source(session, slug)
    rights_service.enable_discovery(session, source, actor=principal.actor)
    session.commit()
    return AdminSourceDetail.model_validate(source)


@router.post("/sources/{slug}/discovery/disable", response_model=AdminSourceDetail)
def disable_discovery(principal: Operator, session: SessionDep, slug: Slug) -> AdminSourceDetail:
    source = admin_service.get_source(session, slug)
    rights_service.disable_discovery(session, source, actor=principal.actor)
    session.commit()
    return AdminSourceDetail.model_validate(source)


@router.post("/sources/{slug}/suspend", response_model=AdminSourceDetail)
def suspend_source(
    principal: Operator, session: SessionDep, slug: Slug, body: SuspendRequest
) -> AdminSourceDetail:
    source = admin_service.get_source(session, slug)
    rights_service.suspend_source(session, source, actor=principal.actor, reason=body.reason)
    session.commit()
    return AdminSourceDetail.model_validate(source)


@router.post("/sources/{slug}/resume", response_model=AdminSourceDetail)
def resume_source(principal: Operator, session: SessionDep, slug: Slug) -> AdminSourceDetail:
    source = admin_service.get_source(session, slug)
    rights_service.resume_source(session, source, actor=principal.actor)
    session.commit()
    return AdminSourceDetail.model_validate(source)


@router.post("/sources/{slug}/jobs", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def queue_job(principal: Operator, session: SessionDep, slug: Slug, body: JobCreate) -> JobOut:
    source = admin_service.get_source(session, slug)
    job = scheduler.enqueue(
        session,
        source,
        requested_by=principal.actor,
        dry_run=body.dry_run,
        max_pages=body.max_pages,
    )
    session.commit()
    return JobOut.model_validate(job)


@router.post(
    "/sources/{slug}/resources",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
def register_resource(
    principal: Operator,
    request: Request,
    slug: Slug,
    body: ImportRow,
    dry_run: bool = False,
) -> RegistrationOut:
    """Register one resource's metadata by hand. Nothing is fetched; rights stay unknown."""
    service = DiscoveryService(request.app.state.session_factory)
    try:
        outcome = service.register(slug, body, initiated_by=principal.actor, dry_run=dry_run)
    except ValueError as exc:  # URL outside the source's approved domains
        raise PolicyViolationError(str(exc)) from exc
    stats = outcome.stats
    return RegistrationOut(
        run_id=outcome.run_id,
        status=outcome.status,
        dry_run=dry_run,
        created=stats.created,
        updated=stats.updated,
        unchanged=stats.unchanged,
        cross_source_duplicates=stats.duplicates,
        changes_detected=stats.changes,
        would_create=stats.would_create,
    )


# ------------------------------------------------------------------ jobs and runs
@router.get("/jobs", response_model=Page[JobOut])
def list_jobs(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    source: SlugQuery = None,
) -> Page[JobOut]:
    return admin_service.list_jobs(session, page_params, status=status_filter, source=source)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(_: Operator, session: SessionDep, job_id: uuid.UUID) -> JobOut:
    job = scheduler.cancel(session, job_id, datetime.now(UTC))
    session.commit()
    return JobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def retry_job(principal: Operator, session: SessionDep, job_id: uuid.UUID) -> JobOut:
    job = scheduler.retry(session, job_id, requested_by=principal.actor)
    session.commit()
    return JobOut.model_validate(job)


@router.get("/runs", response_model=Page[RunOut])
def list_runs(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: Annotated[RunStatus | None, Query(alias="status")] = None,
    source: SlugQuery = None,
) -> Page[RunOut]:
    return admin_service.list_runs(session, page_params, status=status_filter, source=source)


@router.get("/runs/{run_id}", response_model=RunDetail, responses=NOT_FOUND_RESPONSE)
def get_run(_: Viewer, session: SessionDep, run_id: uuid.UUID) -> RunDetail:
    return admin_service.run_detail(session, run_id)


# ------------------------------------------------------------------ resources
@router.get("/resources", response_model=Page[AdminResource])
def list_resources(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: Annotated[ReviewStatus | None, Query(alias="status")] = None,
    source: SlugQuery = None,
    category: ResourceCategory | None = None,
    exam: SlugQuery = None,
    duplicates_only: bool = False,
    missing_only: bool = False,
    q: SearchQuery = None,
) -> Page[AdminResource]:
    return admin_service.list_resources(
        session,
        page_params,
        status=status_filter,
        source=source,
        category=category,
        exam=exam,
        duplicates_only=duplicates_only,
        missing_only=missing_only,
        query=q,
    )


@router.get(
    "/resources/{resource_id}", response_model=AdminResourceDetail, responses=NOT_FOUND_RESPONSE
)
def get_resource(_: Viewer, session: SessionDep, resource_id: uuid.UUID) -> AdminResourceDetail:
    return admin_service.resource_detail(session, resource_id)


@router.post("/resources/{resource_id}/review", response_model=AdminResourceDetail)
def review_resource(
    principal: Reviewer, session: SessionDep, resource_id: uuid.UUID, body: ReviewRequest
) -> AdminResourceDetail:
    record = admin_service.get_resource(session, resource_id)
    apply_review_decision(
        session,
        record,
        new_status=body.new_status,
        reviewer_id=principal.actor,
        notes=body.notes,
        evidence_url=body.evidence_url,
    )
    session.commit()
    return admin_service.resource_detail(session, resource_id)


@router.post("/resources/{resource_id}/quarantine", response_model=AdminResourceDetail)
def quarantine_resource(
    principal: Reviewer, session: SessionDep, resource_id: uuid.UUID, body: QuarantineRequest
) -> AdminResourceDetail:
    record = admin_service.get_resource(session, resource_id)
    rights_service.quarantine_resource(session, record, actor=principal.actor, reason=body.reason)
    session.commit()
    return admin_service.resource_detail(session, resource_id)


# ------------------------------------------------------------------ rights
@router.post("/evidence", response_model=EvidenceOut, status_code=status.HTTP_201_CREATED)
def record_evidence(principal: Reviewer, session: SessionDep, body: EvidenceCreate) -> EvidenceOut:
    subject = (
        admin_service.get_source(session, body.source_slug)
        if body.source_slug
        else admin_service.get_resource(session, body.resource_id)  # type: ignore[arg-type]
    )
    evidence = rights_service.record_evidence(
        session,
        subject,
        evidence_type=body.evidence_type,
        summary=body.summary,
        recorded_by=principal.actor,
        url=body.url,
        license_identifier=body.license_identifier,
        expires_at=body.expires_at,
    )
    session.commit()
    return EvidenceOut.model_validate(evidence)


@router.post("/evidence/{evidence_id}/verify", response_model=EvidenceOut)
def verify_evidence(
    principal: Reviewer, session: SessionDep, evidence_id: uuid.UUID
) -> EvidenceOut:
    evidence = rights_service.verify_evidence(session, evidence_id, verified_by=principal.actor)
    session.commit()
    return EvidenceOut.model_validate(evidence)


@router.post(
    "/permissions", response_model=PermissionChangeOut, status_code=status.HTTP_201_CREATED
)
def set_permission(
    principal: Reviewer, session: SessionDep, body: PermissionUpdate
) -> PermissionChangeOut:
    subject = (
        admin_service.get_source(session, body.source_slug)
        if body.source_slug
        else admin_service.get_resource(session, body.resource_id)  # type: ignore[arg-type]
    )
    change = rights_service.set_permission(
        session,
        subject,
        permission=body.permission,
        new_status=PermissionStatus(body.new_status),
        changed_by=principal.actor,
        reason=body.reason,
        evidence_id=body.evidence_id,
        expires_at=body.expires_at,
    )
    session.commit()
    return PermissionChangeOut.model_validate(change)


# ------------------------------------------------------------------ change events
@router.get("/changes", response_model=Page[ChangeOut])
def list_changes(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: Annotated[ChangeStatus | None, Query(alias="status")] = None,
    requires_verification: bool | None = None,
    source: SlugQuery = None,
) -> Page[ChangeOut]:
    return admin_service.list_changes(
        session,
        page_params,
        status=status_filter,
        requires_verification=requires_verification,
        source=source,
    )


@router.post("/changes/{change_id}/review", response_model=ChangeOut)
def review_change(
    principal: Reviewer, session: SessionDep, change_id: uuid.UUID, body: ChangeReview
) -> ChangeOut:
    change = admin_service.review_change(
        session,
        change_id,
        status=ChangeStatus(body.status),
        actor=principal.actor,
        notes=body.notes,
    )
    session.commit()
    return ChangeOut.model_validate(change)


@router.post(
    "/resources/{resource_id}/acquisition-jobs",
    response_model=AcquisitionJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def queue_acquisition_job(
    principal: Operator,
    session: SessionDep,
    resource_id: uuid.UUID,
    force_refresh: bool = False,
) -> AcquisitionJobOut:
    resource = admin_service.get_resource(session, resource_id)
    job = acquisition_service.enqueue_acquisition(
        session, resource, requested_by=principal.actor, force_refresh=force_refresh
    )
    session.commit()
    return AcquisitionJobOut.model_validate(job)


@router.post("/acquisition-jobs/{job_id}/cancel", response_model=AcquisitionJobOut)
def cancel_acquisition_job(
    _: Operator, session: SessionDep, job_id: uuid.UUID
) -> AcquisitionJobOut:
    job = acquisition_service.cancel_acquisition_job(session, job_id)
    session.commit()
    return AcquisitionJobOut.model_validate(job)


@router.post(
    "/acquisition-jobs/{job_id}/retry",
    response_model=AcquisitionJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_acquisition_job(
    principal: Operator, session: SessionDep, job_id: uuid.UUID
) -> AcquisitionJobOut:
    job = acquisition_service.retry_acquisition_job(session, job_id, requested_by=principal.actor)
    session.commit()
    return AcquisitionJobOut.model_validate(job)


@router.post("/resources/{resource_id}/upload", response_model=AcquisitionOutcomeOut)
def upload_resource_artifact(
    principal: Operator,
    session: SessionDep,
    settings: SettingsDep,
    resource_id: uuid.UUID,
    body: ManualUploadRequest,
) -> AcquisitionOutcomeOut:
    import base64  # noqa: PLC0415
    import binascii  # noqa: PLC0415

    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PolicyViolationError("Invalid base64 payload.") from exc
    storage = ArtifactStorage(settings.storage_root)
    outcome = acquisition_service.ingest_manual_upload(
        session,
        storage,
        resource_id,
        data=raw,
        declared_content_type=body.content_type,
        initiated_by=principal.actor,
        settings=settings,
    )
    session.commit()
    return AcquisitionOutcomeOut(
        resource_id=outcome.resource_id,
        acquisition_id=outcome.acquisition_id,
        status=outcome.status,
        artifact_id=outcome.artifact_id,
        content_checksum=outcome.content_checksum,
        byte_size=outcome.byte_size,
        quarantined=outcome.quarantined,
        reused_existing=outcome.reused_existing,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
    )


@router.get("/resources/{resource_id}/artifacts", response_model=list[ArtifactOut])
def list_resource_artifacts(
    _: Viewer, session: SessionDep, resource_id: uuid.UUID
) -> list[ArtifactOut]:
    from sqlalchemy import select  # noqa: PLC0415

    admin_service.get_resource(session, resource_id)
    rows = session.scalars(
        select(ResourceArtifact)
        .where(ResourceArtifact.resource_id == resource_id)
        .order_by(ResourceArtifact.version.desc())
    ).all()
    return [ArtifactOut.model_validate(r) for r in rows]


@router.post("/resources/{resource_id}/process", response_model=ProcessingOutcomeOut)
def process_resource_now(
    principal: Operator,
    session: SessionDep,
    settings: SettingsDep,
    resource_id: uuid.UUID,
    force: bool = False,
) -> ProcessingOutcomeOut:
    storage = ArtifactStorage(settings.storage_root)
    outcome = processing_service.process_resource(
        session,
        storage,
        resource_id,
        initiated_by=principal.actor,
        force=force,
    )
    session.commit()
    return ProcessingOutcomeOut(
        resource_id=outcome.resource_id,
        document_id=outcome.document_id,
        status=outcome.status.value,
        segment_count=outcome.segment_count,
        skipped_unchanged=outcome.skipped_unchanged,
        needs_ocr=outcome.needs_ocr,
        quality_score=outcome.quality_score,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
    )


@router.get("/resources/{resource_id}/documents", response_model=list[ProcessedDocumentOut])
def list_processed_documents(
    _: Viewer, session: SessionDep, resource_id: uuid.UUID
) -> list[ProcessedDocumentOut]:
    from sqlalchemy import select  # noqa: PLC0415

    admin_service.get_resource(session, resource_id)
    rows = session.scalars(
        select(ProcessedDocument)
        .where(ProcessedDocument.resource_id == resource_id)
        .order_by(ProcessedDocument.processed_at.desc())
    ).all()
    return [ProcessedDocumentOut.model_validate(r) for r in rows]


@router.get("/acquisition-jobs", response_model=list[AcquisitionJobOut])
def list_acquisition_jobs(
    _: Viewer, session: SessionDep, resource_id: uuid.UUID | None = None
) -> list[AcquisitionJobOut]:
    from sqlalchemy import select  # noqa: PLC0415

    stmt = select(AcquisitionJob).order_by(AcquisitionJob.created_at.desc()).limit(100)
    if resource_id is not None:
        stmt = stmt.where(AcquisitionJob.resource_id == resource_id)
    return [AcquisitionJobOut.model_validate(j) for j in session.scalars(stmt).all()]


router.include_router(content_router)
router.include_router(staff_router)
router.include_router(writing_router)
router.include_router(generation_router)
