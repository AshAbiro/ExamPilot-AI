"""Content licensing and review-workflow policy.

These rules are the application-level mirror of the database CHECK constraint
``ck_resource_records_approved_requires_verified_rights``. Both layers exist on
purpose: the service gives clear errors; the database guarantees integrity even
if a future code path forgets to call the service.

Key principle: public availability does not imply permission. Nothing becomes
APPROVED, enters the public question bank, or is used for AI training unless the
relevant right has been explicitly verified.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy.orm import Session

from app.core.errors import PolicyViolationError
from app.models.enums import LicenseCategory, LicenseStatus, PermissionStatus, ReviewStatus
from app.models.resource import ResourceRecord, VerificationRecord

# Phase 1.2 tightening: public endpoints show only resources a reviewer has
# approved (which already requires verified rights) AND whose public display a
# reviewer has permitted. Discovered and pending records are internal: they
# are visible only through the authenticated administrative API.
PUBLIC_VISIBLE_STATUSES: Final = frozenset({ReviewStatus.APPROVED})
PUBLIC_DISPLAY_PERMISSIONS: Final = frozenset(
    {PermissionStatus.ALLOWED, PermissionStatus.CONDITIONAL}
)


def is_publicly_visible(resource: ResourceRecord) -> bool:
    return (
        resource.verification_status in PUBLIC_VISIBLE_STATUSES
        and resource.public_display_status in PUBLIC_DISPLAY_PERMISSIONS
    )


ALLOWED_TRANSITIONS: Final[dict[ReviewStatus, frozenset[ReviewStatus]]] = {
    ReviewStatus.DISCOVERED: frozenset(
        {
            ReviewStatus.PENDING_REVIEW,
            ReviewStatus.RESTRICTED,
            ReviewStatus.REJECTED,
            ReviewStatus.ARCHIVED,
        }
    ),
    ReviewStatus.PENDING_REVIEW: frozenset(
        {
            ReviewStatus.APPROVED,
            ReviewStatus.RESTRICTED,
            ReviewStatus.REJECTED,
            ReviewStatus.DISCOVERED,
            ReviewStatus.ARCHIVED,
        }
    ),
    ReviewStatus.APPROVED: frozenset(
        {ReviewStatus.PENDING_REVIEW, ReviewStatus.RESTRICTED, ReviewStatus.ARCHIVED}
    ),
    ReviewStatus.RESTRICTED: frozenset(
        {ReviewStatus.PENDING_REVIEW, ReviewStatus.REJECTED, ReviewStatus.ARCHIVED}
    ),
    ReviewStatus.REJECTED: frozenset({ReviewStatus.PENDING_REVIEW, ReviewStatus.ARCHIVED}),
    ReviewStatus.ARCHIVED: frozenset({ReviewStatus.PENDING_REVIEW}),
}

# Licence categories that can never justify approval for reuse on their own.
_NON_APPROVABLE_CATEGORIES: Final = frozenset(
    {LicenseCategory.UNKNOWN, LicenseCategory.COPYRIGHT_RESTRICTED}
)


def approval_blockers(resource: ResourceRecord) -> list[str]:
    """Return the reasons a resource cannot be approved (empty list = approvable)."""
    blockers: list[str] = []
    if resource.license_status is not LicenseStatus.VERIFIED:
        blockers.append("license status is not verified")
    if resource.license is None:
        blockers.append("no license is recorded")
    elif resource.license.category in _NON_APPROVABLE_CATEGORIES:
        blockers.append(f"license category '{resource.license.category.value}' cannot be approved")
    if not (resource.permission_evidence and resource.permission_evidence.strip()):
        blockers.append("permission evidence is missing")
    return blockers


def is_public_question_bank_eligible(resource: ResourceRecord) -> bool:
    """Only approved resources with verified, redistributable, commercially usable
    rights may feed the public question bank."""
    return (
        resource.verification_status is ReviewStatus.APPROVED
        and not approval_blockers(resource)
        and resource.redistribution_status is PermissionStatus.ALLOWED
        and resource.commercial_use_status is PermissionStatus.ALLOWED
    )


def is_ai_training_eligible(resource: ResourceRecord) -> bool:
    return (
        resource.verification_status is ReviewStatus.APPROVED
        and not approval_blockers(resource)
        and resource.ai_training_status is PermissionStatus.ALLOWED
    )


def apply_review_decision(
    session: Session,
    resource: ResourceRecord,
    *,
    new_status: ReviewStatus,
    reviewer_id: str,
    notes: str,
    evidence_url: str | None = None,
) -> VerificationRecord:
    """Move a resource through the review workflow and append an audit record.

    The caller owns the transaction (commit/rollback).
    """
    if not reviewer_id.strip():
        raise PolicyViolationError("A reviewer identifier is required.")
    if not notes.strip():
        raise PolicyViolationError("Review decisions require notes.")
    current = resource.verification_status
    if new_status not in ALLOWED_TRANSITIONS[current]:
        raise PolicyViolationError(
            f"Cannot move a resource from '{current.value}' to '{new_status.value}'."
        )
    if new_status is ReviewStatus.APPROVED:
        blockers = approval_blockers(resource)
        if blockers:
            raise PolicyViolationError("Resource cannot be approved: " + "; ".join(blockers) + ".")

    record = VerificationRecord(
        resource_id=resource.id,
        reviewer_id=reviewer_id,
        previous_status=current,
        new_status=new_status,
        license_status=resource.license_status,
        decision_notes=notes,
        evidence_url=evidence_url,
    )
    resource.verification_status = new_status
    session.add(record)
    session.flush()
    return record
