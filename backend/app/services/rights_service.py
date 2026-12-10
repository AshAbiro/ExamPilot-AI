"""Usage-rights workflow: licence evidence, permission changes, expiry, quarantine,
and source enable/disable/suspend.

Deny by default. Every permission starts ``unknown``. Granting a permission
(``allowed`` or ``conditional``) needs licence evidence for the same source or
resource that a *second* person has verified and that has not expired. Every
change is appended to ``permission_changes``; nothing is edited in place
without history. A high source quality level never substitutes for evidence.

The caller owns the transaction (commit/rollback).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, PolicyViolationError
from app.models.discovery import LicenseEvidence, PermissionChange
from app.models.enums import (
    CrawlPolicy,
    EvidenceType,
    PermissionKind,
    PermissionStatus,
    ReviewStatus,
)
from app.models.resource import ResourceLicense, ResourceRecord, Source
from app.services.discovery_service import discovery_blockers
from app.services.resource_policy import apply_review_decision

GRANTS: Final = frozenset({PermissionStatus.ALLOWED, PermissionStatus.CONDITIONAL})
SYSTEM_ACTOR: Final = "system:rights-expiry"

SOURCE_PERMISSION_COLUMNS: Final[dict[PermissionKind, str]] = {
    PermissionKind.METADATA_DISCOVERY: "metadata_collection_status",
    PermissionKind.COMMERCIAL_USE: "commercial_use_status",
    PermissionKind.REDISTRIBUTION: "redistribution_status",
    PermissionKind.AI_TRAINING: "ai_training_status",
}
RESOURCE_PERMISSION_COLUMNS: Final[dict[PermissionKind, str]] = {
    PermissionKind.METADATA_DISCOVERY: "metadata_discovery_status",
    PermissionKind.DOWNLOAD: "download_status",
    PermissionKind.INTERNAL_PROCESSING: "internal_processing_status",
    PermissionKind.STORAGE: "storage_status",
    PermissionKind.COMMERCIAL_USE: "commercial_use_status",
    PermissionKind.REDISTRIBUTION: "redistribution_status",
    PermissionKind.DERIVATIVE_WORKS: "derivative_works_status",
    PermissionKind.AI_TRAINING: "ai_training_status",
    PermissionKind.PUBLIC_DISPLAY: "public_display_status",
}

Subject = Source | ResourceRecord


def _actor(value: str) -> str:
    value = value.strip()
    if not value:
        raise PolicyViolationError("An actor identifier is required.")
    return value[:120]


def _subject_ids(subject: Subject) -> dict[str, uuid.UUID | None]:
    if isinstance(subject, Source):
        return {"source_id": subject.id, "resource_id": None}
    return {"source_id": None, "resource_id": subject.id}


# ------------------------------------------------------------------- evidence
def record_evidence(
    session: Session,
    subject: Subject,
    *,
    evidence_type: EvidenceType,
    summary: str,
    recorded_by: str,
    url: str | None = None,
    license_identifier: str | None = None,
    expires_at: datetime | None = None,
) -> LicenseEvidence:
    if not summary.strip():
        raise PolicyViolationError("Evidence needs a summary of what it establishes.")
    if url is not None and not url.startswith(("https://", "http://")):
        raise PolicyViolationError("Evidence URLs must be http(s) links.")
    license_id = None
    if license_identifier:
        license_ = session.scalars(
            select(ResourceLicense).where(ResourceLicense.identifier == license_identifier)
        ).one_or_none()
        if license_ is None:
            raise NotFoundError(f"Licence '{license_identifier}' is not registered.")
        license_id = license_.id
    evidence = LicenseEvidence(
        **_subject_ids(subject),
        evidence_type=evidence_type,
        url=url,
        license_id=license_id,
        summary=summary.strip(),
        recorded_by=_actor(recorded_by),
        expires_at=expires_at,
    )
    session.add(evidence)
    session.flush()
    return evidence


def verify_evidence(
    session: Session, evidence_id: uuid.UUID, *, verified_by: str, now: datetime | None = None
) -> LicenseEvidence:
    evidence = session.get(LicenseEvidence, evidence_id)
    if evidence is None:
        raise NotFoundError("Evidence was not found.")
    verifier = _actor(verified_by)
    if verifier == evidence.recorded_by:
        raise PolicyViolationError("Evidence must be verified by someone other than its recorder.")
    if evidence.verified:
        return evidence
    evidence.verified = True
    evidence.verified_by = verifier
    evidence.verified_at = now or datetime.now(UTC)
    session.flush()
    return evidence


# ------------------------------------------------------------------- permissions
def _column(subject: Subject, permission: PermissionKind) -> str:
    columns = (
        SOURCE_PERMISSION_COLUMNS if isinstance(subject, Source) else RESOURCE_PERMISSION_COLUMNS
    )
    column = columns.get(permission)
    if column is None:
        raise PolicyViolationError(f"'{permission.value}' is tracked per resource, not per source.")
    return column


def _grant_evidence(  # noqa: PLR0917 - internal helper
    session: Session,
    subject: Subject,
    evidence_id: uuid.UUID | None,
    new_status: PermissionStatus,
    actor: str,
    now: datetime,
) -> LicenseEvidence | None:
    """Load the cited evidence and check it can support this change."""
    evidence: LicenseEvidence | None = None
    if evidence_id is not None:
        evidence = session.get(LicenseEvidence, evidence_id)
        if evidence is None:
            raise NotFoundError("Evidence was not found.")
        subject_ids = _subject_ids(subject)
        if (evidence.source_id, evidence.resource_id) != (
            subject_ids["source_id"],
            subject_ids["resource_id"],
        ):
            raise PolicyViolationError("Evidence belongs to a different source or resource.")
    if new_status not in GRANTS:
        return evidence
    if evidence is None:
        raise PolicyViolationError("Granting a permission requires licence evidence.")
    if not evidence.verified:
        raise PolicyViolationError("Evidence must be verified before it can support a grant.")
    if evidence.expires_at is not None and evidence.expires_at <= now:
        raise PolicyViolationError("The evidence has expired.")
    if evidence.verified_by == actor:
        raise PolicyViolationError(
            "The person granting a permission cannot be the one who verified its evidence."
        )
    return evidence


def set_permission(
    session: Session,
    subject: Subject,
    *,
    permission: PermissionKind,
    new_status: PermissionStatus,
    changed_by: str,
    reason: str,
    evidence_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
    now: datetime | None = None,
) -> PermissionChange:
    """Change one permission, with history. Grants need verified, current evidence."""
    now = now or datetime.now(UTC)
    actor = _actor(changed_by)
    if not reason.strip():
        raise PolicyViolationError("A reason is required for every permission change.")
    if new_status is PermissionStatus.EXPIRED:
        raise PolicyViolationError("'expired' is set by the expiry process, not by hand.")
    column = _column(subject, permission)
    evidence = _grant_evidence(session, subject, evidence_id, new_status, actor, now)
    if evidence is not None and new_status in GRANTS and expires_at is None:
        expires_at = evidence.expires_at
    if expires_at is not None and expires_at <= now:
        raise PolicyViolationError("The expiry date must be in the future.")
    previous: PermissionStatus = getattr(subject, column)
    change = PermissionChange(
        **_subject_ids(subject),
        permission=permission,
        previous_status=previous,
        new_status=new_status,
        evidence_id=evidence.id if evidence else None,
        changed_by=actor,
        reason=reason.strip(),
        expires_at=expires_at if new_status in GRANTS else None,
    )
    setattr(subject, column, new_status)
    if isinstance(subject, ResourceRecord) and new_status in GRANTS and expires_at is not None:
        current = subject.rights_expires_at
        subject.rights_expires_at = expires_at if current is None else min(current, expires_at)
    session.add(change)
    if isinstance(subject, Source) and permission is PermissionKind.METADATA_DISCOVERY:
        _stop_discovery_if_blocked(subject)
    session.flush()
    return change


def expire_permissions(session: Session, now: datetime | None = None) -> int:
    """Turn grants whose expiry has passed into ``expired``. Returns the number expired."""
    now = now or datetime.now(UTC)
    changes = session.scalars(
        select(PermissionChange)
        .where(
            PermissionChange.expires_at.is_not(None),
            PermissionChange.expires_at <= now,
            PermissionChange.new_status.in_(list(GRANTS)),
        )
        .order_by(PermissionChange.created_at)
    ).all()
    expired = 0
    for change in changes:
        subject: Subject | None = (
            session.get(Source, change.source_id)
            if change.source_id
            else session.get(ResourceRecord, change.resource_id)
        )
        if subject is None:
            continue
        column = _column(subject, change.permission)
        if getattr(subject, column) != change.new_status:
            continue  # superseded by a later decision
        latest = session.scalars(
            select(PermissionChange)
            .where(
                PermissionChange.permission == change.permission,
                PermissionChange.source_id == change.source_id
                if change.source_id
                else PermissionChange.resource_id == change.resource_id,
            )
            .order_by(PermissionChange.created_at.desc())
            .limit(1)
        ).one()
        if latest.id != change.id:
            continue
        setattr(subject, column, PermissionStatus.EXPIRED)
        session.add(
            PermissionChange(
                **_subject_ids(subject),
                permission=change.permission,
                previous_status=change.new_status,
                new_status=PermissionStatus.EXPIRED,
                changed_by=SYSTEM_ACTOR,
                reason=f"permission granted on {change.created_at:%Y-%m-%d} expired",
            )
        )
        if isinstance(subject, Source):
            _stop_discovery_if_blocked(subject)
        expired += 1
    session.flush()
    return expired


# ------------------------------------------------------------------- quarantine
def quarantine_resource(
    session: Session, resource: ResourceRecord, *, actor: str, reason: str
) -> None:
    """Hide a resource from every public surface (restricted) and revoke display."""
    if resource.verification_status is not ReviewStatus.RESTRICTED:
        apply_review_decision(
            session,
            resource,
            new_status=ReviewStatus.RESTRICTED,
            reviewer_id=_actor(actor),
            notes=reason,
        )
    if resource.public_display_status is not PermissionStatus.NOT_ALLOWED:
        set_permission(
            session,
            resource,
            permission=PermissionKind.PUBLIC_DISPLAY,
            new_status=PermissionStatus.NOT_ALLOWED,
            changed_by=actor,
            reason=f"quarantined: {reason}",
        )


# ------------------------------------------------------------------- sources
def _stop_discovery_if_blocked(source: Source) -> None:
    if source.discovery_enabled and discovery_blockers(source):
        source.discovery_enabled = False
        source.next_check_at = None


def enable_discovery(session: Session, source: Source, *, actor: str) -> None:
    _actor(actor)
    blockers = discovery_blockers(source)
    if blockers:
        raise PolicyViolationError(
            f"Discovery cannot be enabled for '{source.slug}': " + "; ".join(blockers) + "."
        )
    if source.crawl_policy is CrawlPolicy.NONE:  # also enforced by a database constraint
        raise PolicyViolationError("Discovery needs a crawl policy.")
    source.discovery_enabled = True
    source.next_check_at = datetime.now(UTC)
    session.flush()


def disable_discovery(session: Session, source: Source, *, actor: str) -> None:
    _actor(actor)
    source.discovery_enabled = False
    source.next_check_at = None
    session.flush()


def suspend_source(session: Session, source: Source, *, actor: str, reason: str) -> None:
    if not reason.strip():
        raise PolicyViolationError("A suspension reason is required.")
    _actor(actor)
    source.discovery_enabled = False
    source.next_check_at = None
    source.suspended_at = datetime.now(UTC)
    source.suspension_reason = f"{reason.strip()} (by {actor.strip()[:120]})"
    session.flush()


def resume_source(session: Session, source: Source, *, actor: str) -> None:
    _actor(actor)
    source.suspended_at = None
    source.suspension_reason = None
    session.flush()
