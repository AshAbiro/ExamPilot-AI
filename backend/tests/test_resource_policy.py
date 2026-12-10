"""Licensing policy and review workflow (application layer)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import PolicyViolationError
from app.models.enums import LicenseStatus, PermissionStatus, ReviewStatus
from app.models.resource import ResourceLicense, ResourceRecord, VerificationRecord
from app.services.resource_policy import (
    ALLOWED_TRANSITIONS,
    apply_review_decision,
    approval_blockers,
    is_ai_training_eligible,
    is_public_question_bank_eligible,
)


@pytest.fixture
def record(seeded_session: Session) -> ResourceRecord:
    return seeded_session.scalars(
        select(ResourceRecord).where(ResourceRecord.title.like("BRAC%"))
    ).one()


def _license(session: Session, identifier: str) -> ResourceLicense:
    return session.scalars(
        select(ResourceLicense).where(ResourceLicense.identifier == identifier)
    ).one()


def test_every_status_has_transition_rules() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(ReviewStatus)
    for status, targets in ALLOWED_TRANSITIONS.items():
        assert status not in targets


def test_unreviewed_resource_is_not_eligible(record: ResourceRecord) -> None:
    assert approval_blockers(record)  # several reasons
    assert not is_public_question_bank_eligible(record)
    assert not is_ai_training_eligible(record)


def test_cannot_skip_review_and_approve_directly(
    seeded_session: Session, record: ResourceRecord
) -> None:
    with pytest.raises(PolicyViolationError, match="from 'discovered' to 'approved'"):
        apply_review_decision(
            seeded_session, record, new_status=ReviewStatus.APPROVED, reviewer_id="r1", notes="ok"
        )


def test_unknown_license_cannot_be_approved(
    seeded_session: Session, record: ResourceRecord
) -> None:
    apply_review_decision(
        seeded_session,
        record,
        new_status=ReviewStatus.PENDING_REVIEW,
        reviewer_id="r1",
        notes="Queued",
    )
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "something"
    with pytest.raises(PolicyViolationError, match="cannot be approved"):
        apply_review_decision(
            seeded_session,
            record,
            new_status=ReviewStatus.APPROVED,
            reviewer_id="r1",
            notes="Approve",
        )
    assert record.verification_status is ReviewStatus.PENDING_REVIEW


def test_full_workflow_creates_audit_trail(seeded_session: Session, record: ResourceRecord) -> None:
    apply_review_decision(
        seeded_session,
        record,
        new_status=ReviewStatus.PENDING_REVIEW,
        reviewer_id="r1",
        notes="Queued for licence review",
    )
    record.license_id = _license(seeded_session, "CC-BY-4.0").id
    seeded_session.flush()
    seeded_session.refresh(record)
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "Licence statement captured 2026-12-10"
    record.redistribution_status = PermissionStatus.ALLOWED
    record.commercial_use_status = PermissionStatus.ALLOWED
    audit = apply_review_decision(
        seeded_session,
        record,
        new_status=ReviewStatus.APPROVED,
        reviewer_id="r2",
        notes="Rights verified",
        evidence_url="https://example.org/licence",
    )
    assert audit.previous_status is ReviewStatus.PENDING_REVIEW
    assert audit.new_status is ReviewStatus.APPROVED
    assert audit.license_status is LicenseStatus.VERIFIED
    assert is_public_question_bank_eligible(record)
    assert not is_ai_training_eligible(record)  # AI-training right not granted
    trail = seeded_session.scalars(
        select(VerificationRecord).where(VerificationRecord.resource_id == record.id)
    ).all()
    assert [t.new_status for t in trail] == [ReviewStatus.PENDING_REVIEW, ReviewStatus.APPROVED]


def test_restricted_redistribution_blocks_question_bank(
    seeded_session: Session, record: ResourceRecord
) -> None:
    record.verification_status = ReviewStatus.PENDING_REVIEW
    record.license_id = _license(seeded_session, "CC-BY-NC-4.0").id
    seeded_session.flush()
    seeded_session.refresh(record)
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "NC licence"
    record.redistribution_status = PermissionStatus.ALLOWED
    record.commercial_use_status = PermissionStatus.NOT_ALLOWED
    apply_review_decision(
        seeded_session, record, new_status=ReviewStatus.APPROVED, reviewer_id="r", notes="NC"
    )
    assert not is_public_question_bank_eligible(record)


@pytest.mark.parametrize(("reviewer", "notes"), [("", "notes"), ("r1", "  ")])
def test_decisions_require_reviewer_and_notes(
    seeded_session: Session, record: ResourceRecord, reviewer: str, notes: str
) -> None:
    with pytest.raises(PolicyViolationError):
        apply_review_decision(
            seeded_session,
            record,
            new_status=ReviewStatus.PENDING_REVIEW,
            reviewer_id=reviewer,
            notes=notes,
        )
