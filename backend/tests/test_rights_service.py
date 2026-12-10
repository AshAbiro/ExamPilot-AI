"""Deny-by-default rights management: evidence, four-eyes grants, expiry, quarantine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import PolicyViolationError
from app.models.discovery import LicenseEvidence, PermissionChange
from app.models.enums import (
    CrawlPolicy,
    EvidenceType,
    LicenseStatus,
    PermissionKind,
    PermissionStatus,
    ReviewStatus,
)
from app.models.resource import ResourceRecord, Source
from app.services import rights_service
from app.services.resource_policy import is_publicly_visible

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _resource(session: Session) -> ResourceRecord:
    record = session.scalars(select(ResourceRecord).order_by(ResourceRecord.title)).first()
    assert record is not None
    return record


def _verified_evidence(
    session: Session, subject: Source | ResourceRecord, *, expires_at: datetime | None = None
) -> LicenseEvidence:
    evidence = rights_service.record_evidence(
        session,
        subject,
        evidence_type=EvidenceType.WRITTEN_PERMISSION,
        summary="Signed letter allowing public display of metadata",
        recorded_by="alice",
        url="https://example.org/letter",
        expires_at=expires_at,
    )
    rights_service.verify_evidence(session, evidence.id, verified_by="bob", now=NOW)
    return evidence


def test_every_right_starts_unknown(seeded_session: Session) -> None:
    for record in seeded_session.scalars(select(ResourceRecord)):
        for column in rights_service.RESOURCE_PERMISSION_COLUMNS.values():
            assert getattr(record, column) is PermissionStatus.UNKNOWN


def test_grant_without_evidence_is_refused(seeded_session: Session) -> None:
    with pytest.raises(PolicyViolationError, match="requires licence evidence"):
        rights_service.set_permission(
            seeded_session,
            _resource(seeded_session),
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="looks fine",
            now=NOW,
        )


def test_unverified_evidence_cannot_support_a_grant(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    evidence = rights_service.record_evidence(
        seeded_session,
        record,
        evidence_type=EvidenceType.TERMS_OF_USE,
        summary="Terms page",
        recorded_by="alice",
    )
    with pytest.raises(PolicyViolationError, match="verified"):
        rights_service.set_permission(
            seeded_session,
            record,
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.CONDITIONAL,
            changed_by="carol",
            reason="terms allow linking",
            evidence_id=evidence.id,
            now=NOW,
        )


def test_recorder_cannot_verify_own_evidence(seeded_session: Session) -> None:
    evidence = rights_service.record_evidence(
        seeded_session,
        _resource(seeded_session),
        evidence_type=EvidenceType.OTHER,
        summary="Phone call",
        recorded_by="alice",
    )
    with pytest.raises(PolicyViolationError, match="someone other than its recorder"):
        rights_service.verify_evidence(seeded_session, evidence.id, verified_by="alice")


def test_verifier_cannot_also_grant(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    evidence = _verified_evidence(seeded_session, record)
    with pytest.raises(PolicyViolationError, match="cannot be the one who verified"):
        rights_service.set_permission(
            seeded_session,
            record,
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.ALLOWED,
            changed_by="bob",
            reason="letter",
            evidence_id=evidence.id,
            now=NOW,
        )


def test_evidence_must_belong_to_the_subject(seeded_session: Session) -> None:
    records = list(seeded_session.scalars(select(ResourceRecord).order_by(ResourceRecord.title)))
    evidence = _verified_evidence(seeded_session, records[0])
    with pytest.raises(PolicyViolationError, match="different source or resource"):
        rights_service.set_permission(
            seeded_session,
            records[1],
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="letter",
            evidence_id=evidence.id,
            now=NOW,
        )


def test_valid_grant_is_recorded_with_history(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    evidence = _verified_evidence(seeded_session, record, expires_at=NOW + timedelta(days=30))
    change = rights_service.set_permission(
        seeded_session,
        record,
        permission=PermissionKind.PUBLIC_DISPLAY,
        new_status=PermissionStatus.ALLOWED,
        changed_by="carol",
        reason="signed letter",
        evidence_id=evidence.id,
        now=NOW,
    )
    assert record.public_display_status is PermissionStatus.ALLOWED
    assert (change.previous_status, change.new_status) == (
        PermissionStatus.UNKNOWN,
        PermissionStatus.ALLOWED,
    )
    assert change.expires_at == NOW + timedelta(days=30)  # inherited from the evidence
    assert record.rights_expires_at == NOW + timedelta(days=30)
    # A display grant alone does not publish anything: review approval is separate.
    assert not is_publicly_visible(record)


def test_expired_evidence_is_refused(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    evidence = _verified_evidence(seeded_session, record, expires_at=NOW - timedelta(days=1))
    with pytest.raises(PolicyViolationError, match="expired"):
        rights_service.set_permission(
            seeded_session,
            record,
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="old letter",
            evidence_id=evidence.id,
            now=NOW,
        )


def test_expired_cannot_be_set_by_hand(seeded_session: Session) -> None:
    with pytest.raises(PolicyViolationError, match="expiry process"):
        rights_service.set_permission(
            seeded_session,
            _resource(seeded_session),
            permission=PermissionKind.STORAGE,
            new_status=PermissionStatus.EXPIRED,
            changed_by="carol",
            reason="x",
            now=NOW,
        )


def test_denials_need_no_evidence_but_need_a_reason(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    with pytest.raises(PolicyViolationError, match="reason"):
        rights_service.set_permission(
            seeded_session,
            record,
            permission=PermissionKind.AI_TRAINING,
            new_status=PermissionStatus.NOT_ALLOWED,
            changed_by="carol",
            reason="  ",
        )
    rights_service.set_permission(
        seeded_session,
        record,
        permission=PermissionKind.AI_TRAINING,
        new_status=PermissionStatus.NOT_ALLOWED,
        changed_by="carol",
        reason="terms forbid training",
    )
    assert record.ai_training_status is PermissionStatus.NOT_ALLOWED


def test_expiry_turns_grants_into_expired(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    evidence = _verified_evidence(seeded_session, record, expires_at=NOW + timedelta(days=1))
    rights_service.set_permission(
        seeded_session,
        record,
        permission=PermissionKind.PUBLIC_DISPLAY,
        new_status=PermissionStatus.ALLOWED,
        changed_by="carol",
        reason="letter",
        evidence_id=evidence.id,
        now=NOW,
    )
    assert rights_service.expire_permissions(seeded_session, now=NOW) == 0
    assert rights_service.expire_permissions(seeded_session, now=NOW + timedelta(days=2)) == 1
    assert record.public_display_status is PermissionStatus.EXPIRED
    history = seeded_session.scalars(
        select(PermissionChange.new_status).order_by(PermissionChange.created_at)
    ).all()
    assert history[-1] is PermissionStatus.EXPIRED
    # Idempotent.
    assert rights_service.expire_permissions(seeded_session, now=NOW + timedelta(days=3)) == 0


def test_source_metadata_block_switches_discovery_off(seeded_session: Session) -> None:
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    assert source.crawl_policy is not CrawlPolicy.NONE
    rights_service.enable_discovery(seeded_session, source, actor="op")
    assert source.discovery_enabled is True
    rights_service.set_permission(
        seeded_session,
        source,
        permission=PermissionKind.METADATA_DISCOVERY,
        new_status=PermissionStatus.NOT_ALLOWED,
        changed_by="carol",
        reason="publisher asked us to stop",
    )
    assert source.discovery_enabled is False
    assert source.next_check_at is None
    with pytest.raises(PolicyViolationError):
        rights_service.enable_discovery(seeded_session, source, actor="op")


def test_commercial_platform_discovery_cannot_be_enabled(seeded_session: Session) -> None:
    source = seeded_session.scalars(
        select(Source).where(Source.category == "commercial_platform")
    ).first()
    assert source is not None
    with pytest.raises(PolicyViolationError, match="crawl policy"):
        rights_service.enable_discovery(seeded_session, source, actor="op")


def test_quarantine_hides_an_approved_resource(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "fixture"
    record.verification_status = ReviewStatus.APPROVED
    record.public_display_status = PermissionStatus.ALLOWED
    seeded_session.flush()
    assert is_publicly_visible(record)
    rights_service.quarantine_resource(
        seeded_session, record, actor="carol", reason="takedown request"
    )
    assert record.verification_status is ReviewStatus.RESTRICTED
    assert record.public_display_status is PermissionStatus.NOT_ALLOWED
    assert not is_publicly_visible(record)


def test_source_level_only_permissions_are_checked(seeded_session: Session) -> None:
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    with pytest.raises(PolicyViolationError, match="per resource"):
        rights_service.set_permission(
            seeded_session,
            source,
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.NOT_ALLOWED,
            changed_by="carol",
            reason="x",
        )


def test_approval_alone_does_not_make_a_resource_public(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "fixture"
    record.verification_status = ReviewStatus.APPROVED
    seeded_session.flush()
    assert record.public_display_status is PermissionStatus.UNKNOWN
    assert not is_publicly_visible(record)
