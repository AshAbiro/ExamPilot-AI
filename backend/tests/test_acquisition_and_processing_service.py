"""Backend tests for Phase 1.3 (acquisition) and Phase 1.4 (preprocessing)."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.errors import PolicyViolationError
from app.main import create_app
from app.models.acquisition import (
    AcquisitionJob,
    DocumentSegment,
    ProcessedDocument,
    ProcessingJob,
    ResourceArtifact,
)
from app.models.enums import (
    AcquisitionAttemptStatus,
    AcquisitionStatus,
    AdminRole,
    EvidenceType,
    JobStatus,
    LicenseStatus,
    PermissionKind,
    PermissionStatus,
    ProcessingStatus,
    ReviewStatus,
)
from app.models.resource import ResourceAcquisition, ResourceLicense, ResourceRecord
from app.services import (
    acquisition_service,
    admin_auth,
    job_recovery,
    processing_service,
    rights_service,
)
from app.services.resource_policy import apply_review_decision
from data_pipeline.acquisition.downloader import SafeAcquisitionFetcher
from data_pipeline.acquisition.policy import AcquisitionPolicy
from data_pipeline.acquisition.storage import ArtifactStorage
from tests.conftest import make_settings
from tests.discovery_support import session_factory_for
from tests.test_api_admin import LOOPBACK


def _grant_rights(
    session: Session,
    resource: ResourceRecord,
    *,
    download: bool = True,
    storage: bool = True,
    processing: bool = True,
) -> None:
    cc_by = session.scalars(
        select(ResourceLicense).where(ResourceLicense.identifier == "CC-BY-4.0")
    ).one()
    source = resource.source
    source.review_status = ReviewStatus.APPROVED
    source.acquisition_allowed = True
    # Approve exactly the host the resource lives on; any other domain must stay blocked.
    host = urlsplit(resource.source_url).hostname
    assert host is not None
    source.approved_domains = [host]

    resource.license_id = cc_by.id
    resource.license_status = LicenseStatus.VERIFIED
    resource.permission_evidence = "Verified open licence"
    if resource.verification_status is ReviewStatus.DISCOVERED:
        apply_review_decision(
            session, resource, new_status=ReviewStatus.PENDING_REVIEW, reviewer_id="r1", notes="q"
        )
    apply_review_decision(
        session, resource, new_status=ReviewStatus.APPROVED, reviewer_id="r2", notes="ok"
    )
    ev = rights_service.record_evidence(
        session,
        resource,
        evidence_type=EvidenceType.LICENSE_FILE,
        summary="CC-BY-4.0 verified",
        recorded_by="alice",
        license_identifier="CC-BY-4.0",
    )
    rights_service.verify_evidence(session, ev.id, verified_by="bob")

    if download:
        rights_service.set_permission(
            session,
            resource,
            permission=PermissionKind.DOWNLOAD,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="cc-by",
            evidence_id=ev.id,
        )
    if storage:
        rights_service.set_permission(
            session,
            resource,
            permission=PermissionKind.STORAGE,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="cc-by",
            evidence_id=ev.id,
        )
    if processing:
        rights_service.set_permission(
            session,
            resource,
            permission=PermissionKind.INTERNAL_PROCESSING,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="cc-by",
            evidence_id=ev.id,
        )
    session.flush()


def _admin_client(session: Session, **settings: object) -> Iterator[TestClient]:
    """Admin API client that connects from loopback, as the local-only rule requires."""
    app = create_app(make_settings(admin_api_enabled=True, **settings))

    def _override() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = _override
    with TestClient(app, raise_server_exceptions=False, client=LOOPBACK) as client:
        app.state.session_factory = session_factory_for(session)
        yield client


def _fetcher_with_body(body: bytes, content_type: str) -> SafeAcquisitionFetcher:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                stream=httpx.ByteStream(body),
                headers={"content-type": content_type, "etag": '"etag-1"'},
            )
        ),
        follow_redirects=False,
    )
    return SafeAcquisitionFetcher(
        client=client,
        policy=AcquisitionPolicy(min_seconds_between_requests_per_host=1.0),
        resolver=lambda _h: ["93.184.216.34"],
        sleep=lambda _s: None,
    )


def test_unknown_rights_block_acquisition_and_processing(
    seeded_session: Session, tmp_path: Path
) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    storage = ArtifactStorage(tmp_path)
    settings = make_settings(storage_root=tmp_path)

    with pytest.raises(PolicyViolationError, match="Acquisition blocked"):
        acquisition_service.acquire_resource(
            seeded_session,
            storage,
            resource.id,
            initiated_by="cli:test",
            settings=settings,
        )
    assert resource.acquisition_status is AcquisitionStatus.BLOCKED
    attempts = seeded_session.scalars(
        select(ResourceAcquisition).where(ResourceAcquisition.resource_id == resource.id)
    ).all()
    assert len(attempts) == 1
    assert attempts[0].status is AcquisitionAttemptStatus.BLOCKED

    with pytest.raises(PolicyViolationError, match="Processing blocked"):
        processing_service.process_resource(
            seeded_session,
            storage,
            resource.id,
            initiated_by="cli:test",
        )


def test_acquire_store_verify_and_incremental_process(
    seeded_session: Session, tmp_path: Path
) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource)

    storage = ArtifactStorage(tmp_path)
    settings = make_settings(storage_root=tmp_path)
    payload = (
        b"# IELTS Reading Sample\n\n"
        b"Passage 1: Urban trees reduce summer temperatures across dense cities.\n\n"
        b"1. What do urban trees reduce?\n\nAnswer: Summer temperatures.\n"
    )
    fetcher = _fetcher_with_body(payload, "text/markdown")
    acq = acquisition_service.acquire_resource(
        seeded_session,
        storage,
        resource.id,
        initiated_by="cli:op",
        settings=settings,
        fetcher=fetcher,
    )
    assert acq.status == "succeeded", (acq.error_code, acq.error_message)
    assert resource.acquisition_status is AcquisitionStatus.ACQUIRED
    assert resource.content_checksum == acq.content_checksum

    integrity = acquisition_service.verify_resource_artifact(seeded_session, storage, resource.id)
    assert integrity["integrity_ok"] is True

    # Process into structured segments
    proc1 = processing_service.process_resource(
        seeded_session, storage, resource.id, initiated_by="cli:op"
    )
    assert proc1.status is ProcessingStatus.SUCCEEDED
    assert proc1.segment_count >= 3
    assert not proc1.skipped_unchanged

    # Incremental second run skips unchanged checksum & version
    proc2 = processing_service.process_resource(
        seeded_session, storage, resource.id, initiated_by="cli:op"
    )
    assert proc2.skipped_unchanged
    assert proc2.document_id == proc1.document_id

    doc = seeded_session.get(ProcessedDocument, proc1.document_id)
    assert doc is not None
    assert doc.provenance["source_url"] == resource.source_url
    segs = seeded_session.scalars(
        select(DocumentSegment).where(DocumentSegment.document_id == doc.id)
    ).all()
    assert len(segs) == proc1.segment_count


def test_duplicate_checksum_flags_duplicate_without_crashing(
    seeded_session: Session, tmp_path: Path
) -> None:
    records = list(seeded_session.scalars(select(ResourceRecord).order_by(ResourceRecord.id)))
    assert len(records) >= 2
    r1, r2 = records[0], records[1]
    _grant_rights(seeded_session, r1)
    _grant_rights(seeded_session, r2)

    storage = ArtifactStorage(tmp_path)
    settings = make_settings(storage_root=tmp_path)
    same_bytes = b"Shared educational text about mathematics and reasoning."
    out1 = acquisition_service.acquire_resource(
        seeded_session,
        storage,
        r1.id,
        initiated_by="op",
        settings=settings,
        fetcher=_fetcher_with_body(same_bytes, "text/plain"),
    )
    assert out1.status == "succeeded"

    out2 = acquisition_service.acquire_resource(
        seeded_session,
        storage,
        r2.id,
        initiated_by="op",
        settings=settings,
        fetcher=_fetcher_with_body(same_bytes, "text/plain"),
    )
    assert out2.status == "duplicate"
    assert r2.possible_duplicate_of_id == r1.id


def test_quarantine_invalid_remote_payload(seeded_session: Session, tmp_path: Path) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource)
    storage = ArtifactStorage(tmp_path)
    settings = make_settings(storage_root=tmp_path)

    out = acquisition_service.acquire_resource(
        seeded_session,
        storage,
        resource.id,
        initiated_by="op",
        settings=settings,
        fetcher=_fetcher_with_body(b"MZ\x90\x00not_a_pdf", "application/pdf"),
    )
    assert out.status == "quarantined"
    assert out.quarantined is True
    assert resource.acquisition_status is AcquisitionStatus.FAILED
    artifact = seeded_session.scalars(
        select(ResourceArtifact).where(ResourceArtifact.resource_id == resource.id)
    ).one()
    assert artifact.quarantined is True


def test_admin_api_upload_and_process_endpoints(seeded_session: Session, tmp_path: Path) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource, download=False)
    _, secret = admin_auth.create_token(
        seeded_session, name="op-token", role=AdminRole.OPERATOR, created_by="test"
    )
    seeded_session.flush()

    client_gen = _admin_client(seeded_session, storage_root=tmp_path)
    client: TestClient = next(client_gen)
    try:
        headers = {"Authorization": f"Bearer {secret}"}
        b64 = base64.b64encode(b"# Sample Guide\n\nPractice paragraph for IELTS.").decode()
        up = client.post(
            f"/api/v1/admin/resources/{resource.id}/upload",
            headers=headers,
            json={"content_base64": b64, "content_type": "text/markdown"},
        )
        assert up.status_code == 200, up.text
        assert up.json()["status"] == "succeeded"

        proc = client.post(
            f"/api/v1/admin/resources/{resource.id}/process",
            headers=headers,
        )
        assert proc.status_code == 200, proc.text
        assert proc.json()["status"] == "succeeded"

        docs = client.get(f"/api/v1/admin/resources/{resource.id}/documents", headers=headers)
        assert docs.status_code == 200
        assert len(docs.json()) == 1
    finally:
        client_gen.close()


def test_acquisition_job_queue_enqueue_and_cancel(seeded_session: Session) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource)
    job = acquisition_service.enqueue_acquisition(seeded_session, resource, requested_by="op1")
    cancelled = acquisition_service.cancel_acquisition_job(seeded_session, job.id)
    assert cancelled.status.value == "cancelled"


def test_rights_block_audit_survives_the_failed_request(
    seeded_session: Session, tmp_path: Path
) -> None:
    factory = session_factory_for(seeded_session)
    resource_id = seeded_session.scalars(select(ResourceRecord.id)).first()
    assert resource_id is not None
    settings = make_settings(storage_root=tmp_path)

    with factory() as request_session:
        with pytest.raises(PolicyViolationError, match="Acquisition blocked"):
            acquisition_service.acquire_resource(
                request_session,
                ArtifactStorage(tmp_path),
                resource_id,
                initiated_by="cli:test",
                settings=settings,
            )
        request_session.rollback()  # what an error response does to the request's session

    with factory() as check:
        audits = check.scalars(
            select(ResourceAcquisition).where(ResourceAcquisition.resource_id == resource_id)
        ).all()
        assert [a.status for a in audits] == [AcquisitionAttemptStatus.BLOCKED]
        assert audits[0].error_code == "rights_blocked"
        record = check.get(ResourceRecord, resource_id)
        assert record is not None
        assert record.acquisition_status is AcquisitionStatus.BLOCKED


def test_stale_running_jobs_are_requeued_then_failed(seeded_session: Session) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource)
    job = acquisition_service.enqueue_acquisition(seeded_session, resource, requested_by="op1")
    now = datetime.now(UTC)
    job.status = JobStatus.RUNNING
    job.locked_by = "dead-worker"
    job.locked_at = now - timedelta(hours=2)
    job.attempts = 1
    seeded_session.flush()

    fresh = timedelta(minutes=30)
    assert (
        job_recovery.recover_stale_jobs(seeded_session, AcquisitionJob, now=now, stale_after=fresh)
        == 1
    )
    assert job.status is JobStatus.QUEUED
    assert job.locked_by is None
    assert job.next_attempt_at is not None and job.next_attempt_at > now
    assert "stale" in (job.last_error or "")

    # A job that is still within its lease is left alone.
    job.status = JobStatus.RUNNING
    job.locked_by = "live-worker"
    job.locked_at = now - timedelta(minutes=5)
    seeded_session.flush()
    assert (
        job_recovery.recover_stale_jobs(seeded_session, AcquisitionJob, now=now, stale_after=fresh)
        == 0
    )
    assert job.status is JobStatus.RUNNING

    # Once attempts are used up, a stale job fails instead of looping forever.
    job.locked_at = now - timedelta(hours=2)
    job.attempts = job.max_attempts
    seeded_session.flush()
    job_recovery.recover_stale_jobs(seeded_session, AcquisitionJob, now=now, stale_after=fresh)
    assert job.status is JobStatus.FAILED
    assert job.finished_at is not None


def test_worker_crash_does_not_strand_acquisition_job(
    seeded_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource)
    job = acquisition_service.enqueue_acquisition(seeded_session, resource, requested_by="op1")
    seeded_session.flush()

    def _crash(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(acquisition_service, "acquire_resource", _crash)
    factory = session_factory_for(seeded_session)
    ran = acquisition_service.drain_acquisition_jobs(
        factory,
        storage=ArtifactStorage(tmp_path),
        settings=make_settings(storage_root=tmp_path),
        worker_id="w1",
        limit=1,
    )
    assert ran == 1
    seeded_session.expire_all()
    stored = seeded_session.get(AcquisitionJob, job.id)
    assert stored is not None
    assert stored.status is JobStatus.QUEUED  # retried later, not stuck RUNNING
    assert "RuntimeError: disk full" in (stored.last_error or "")


def test_worker_crash_does_not_strand_processing_job(
    seeded_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resource = seeded_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    _grant_rights(seeded_session, resource, download=False)
    storage = ArtifactStorage(tmp_path)
    acquisition_service.ingest_manual_upload(
        seeded_session,
        storage,
        resource.id,
        data=b"# Guide\n\nA practice paragraph.",
        declared_content_type="text/markdown",
        initiated_by="op1",
        settings=make_settings(storage_root=tmp_path),
    )
    job = processing_service.enqueue_processing(seeded_session, resource, requested_by="op1")
    seeded_session.flush()

    def _crash(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("extractor bug")

    monkeypatch.setattr(processing_service, "process_resource", _crash)
    ran = processing_service.drain_processing_jobs(
        session_factory_for(seeded_session), storage=storage, worker_id="w1", limit=1
    )
    assert ran == 1
    seeded_session.expire_all()
    stored = seeded_session.get(ProcessingJob, job.id)
    assert stored is not None
    assert stored.status is JobStatus.QUEUED
    assert "RuntimeError: extractor bug" in (stored.last_error or "")
