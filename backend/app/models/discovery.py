"""Phase 1.2: resource discovery, change detection, rights history and admin tokens.

Discovery stores *metadata observations* only. No document or dataset content is
stored by anything in this module.

Deletion behaviour: history tables (runs, events, snapshots, change events,
permission changes, licence evidence) use RESTRICT or SET NULL so audit trails
survive; classifications and snapshots are owned by their resource (CASCADE),
because resources are archived, not deleted, in normal operation.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import (
    AdminRole,
    ChangeStatus,
    ChangeType,
    ClassificationDimension,
    ConfidenceLevel,
    EventOutcome,
    EvidenceType,
    JobStatus,
    JobTrigger,
    PermissionKind,
    PermissionStatus,
    RunStatus,
)
from app.models.resource import ResourceLicense, ResourceRecord, Source

_ONE_SUBJECT = (
    "(source_id IS NOT NULL AND resource_id IS NULL) "
    "OR (source_id IS NULL AND resource_id IS NOT NULL)"
)


class DiscoveryJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A request to run discovery for one source (the scheduler's queue)."""

    __tablename__ = "discovery_jobs"
    __table_args__ = (
        # At most one queued-or-running job per source: duplicate execution is
        # impossible even with several schedulers or API calls racing.
        Index(
            "uq_discovery_jobs_active_per_source",
            "source_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_discovery_jobs_status_due", "status", "next_attempt_at"),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="attempts_range"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        CheckConstraint("max_pages BETWEEN 1 AND 1000", name="max_pages_range"),
        CheckConstraint(
            "status <> 'running' OR (locked_by IS NOT NULL AND locked_at IS NOT NULL)",
            name="running_requires_lock",
        ),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "discovery_job_status"),
        default=JobStatus.QUEUED,
        server_default=JobStatus.QUEUED.value,
    )
    trigger: Mapped[JobTrigger] = mapped_column(str_enum(JobTrigger, "discovery_job_trigger"))
    dry_run: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    max_pages: Mapped[int] = mapped_column(Integer, server_default=text("50"))
    requested_by: Mapped[str] = mapped_column(String(120))
    retry_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discovery_jobs.id", ondelete="SET NULL")
    )
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("3"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(120))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    source: Mapped[Source] = relationship()


class DiscoveryRun(UUIDPrimaryKeyMixin, Base):
    """One execution of discovery for one source, with its counters."""

    __tablename__ = "discovery_runs"
    __table_args__ = (
        Index("ix_discovery_runs_source_started", "source_id", "started_at"),
        CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at", name="finished_after_start"
        ),
        CheckConstraint(
            "pages_fetched >= 0 AND requests_made >= 0 AND items_found >= 0 "
            "AND resources_created >= 0 AND resources_updated >= 0 "
            "AND resources_unchanged >= 0 AND duplicates >= 0 AND errors >= 0 "
            "AND changes_detected >= 0",
            name="counters_non_negative",
        ),
        CheckConstraint(
            "status = 'running' OR finished_at IS NOT NULL", name="finished_when_not_running"
        ),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discovery_jobs.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "discovery_run_status"),
        default=RunStatus.RUNNING,
        server_default=RunStatus.RUNNING.value,
        index=True,
    )
    dry_run: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    methods: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), server_default=text("'{}'::varchar[]")
    )
    initiated_by: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True when every enumerating method finished without hitting a limit; only
    # complete runs may mark resources as removed.
    complete: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    pages_fetched: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    requests_made: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    items_found: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    resources_created: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    resources_updated: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    resources_unchanged: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    duplicates: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    errors: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    changes_detected: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error_summary: Mapped[str | None] = mapped_column(Text)

    source: Mapped[Source] = relationship()
    job: Mapped[DiscoveryJob | None] = relationship()


class DiscoveryEvent(Base):
    """Structured audit log of every network decision made during a run."""

    __tablename__ = "discovery_events"
    __table_args__ = (
        CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599", name="http_status_range"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("discovery_runs.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[EventOutcome] = mapped_column(str_enum(EventOutcome, "discovery_event_outcome"))
    url: Mapped[str | None] = mapped_column(String(2000))
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(80))
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResourceClassification(UUIDPrimaryKeyMixin, Base):
    """One classification label with its evidence. Several per dimension are allowed."""

    __tablename__ = "resource_classifications"
    __table_args__ = (
        UniqueConstraint("resource_id", "dimension", "value", "classifier"),
        Index("ix_resource_classifications_dimension_value", "dimension", "value"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="CASCADE"), index=True
    )
    dimension: Mapped[ClassificationDimension] = mapped_column(
        str_enum(ClassificationDimension, "classification_dimension")
    )
    value: Mapped[str] = mapped_column(String(80))
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        str_enum(ConfidenceLevel, "classification_confidence")
    )
    evidence: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    classifier: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    resource: Mapped[ResourceRecord] = relationship()


class ResourceSnapshot(UUIDPrimaryKeyMixin, Base):
    """A metadata observation. A new version is stored only when metadata changes."""

    __tablename__ = "resource_snapshots"
    __table_args__ = (
        UniqueConstraint("resource_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599", name="http_status_range"
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discovery_runs.id", ondelete="SET NULL"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    publication_date: Mapped[date | None] = mapped_column(Date)
    final_url: Mapped[str | None] = mapped_column(String(2000))
    http_status: Mapped[int | None] = mapped_column(Integer)
    http_etag: Mapped[str | None] = mapped_column(String(300))
    http_last_modified: Mapped[str | None] = mapped_column(String(100))
    content_type: Mapped[str | None] = mapped_column(String(200))
    declared_license: Mapped[str | None] = mapped_column(String(200))
    metadata_fingerprint: Mapped[str] = mapped_column(String(64))


class ChangeEvent(UUIDPrimaryKeyMixin, Base):
    """A detected change. Rule-relevant changes wait for human verification."""

    __tablename__ = "change_events"
    __table_args__ = (
        Index("ix_change_events_status_created", "status", "created_at"),
        CheckConstraint(
            "status = 'open' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="closed_requires_reviewer",
        ),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discovery_runs.id", ondelete="SET NULL"), index=True
    )
    change_type: Mapped[ChangeType] = mapped_column(str_enum(ChangeType, "change_type"))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    requires_verification: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    status: Mapped[ChangeStatus] = mapped_column(
        str_enum(ChangeStatus, "change_status"),
        default=ChangeStatus.OPEN,
        server_default=ChangeStatus.OPEN.value,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LicenseEvidence(UUIDPrimaryKeyMixin, Base):
    """Evidence about the rights of one source or resource (a link plus a summary)."""

    __tablename__ = "license_evidence"
    __table_args__ = (
        CheckConstraint(_ONE_SUBJECT, name="exactly_one_subject"),
        CheckConstraint("length(btrim(summary)) > 0", name="summary_present"),
        CheckConstraint("url IS NULL OR url ~ '^https?://'", name="url_scheme"),
        CheckConstraint(
            "NOT verified OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="verified_requires_reviewer",
        ),
        CheckConstraint(
            "NOT verified OR verified_by <> recorded_by", name="verifier_differs_from_recorder"
        ),
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(str_enum(EvidenceType, "evidence_type"))
    url: Mapped[str | None] = mapped_column(String(2000))
    license_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_licenses.id", ondelete="RESTRICT")
    )
    summary: Mapped[str] = mapped_column(Text)
    recorded_by: Mapped[str] = mapped_column(String(120))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    verified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    verified_by: Mapped[str | None] = mapped_column(String(120))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    license: Mapped[ResourceLicense | None] = relationship()


class PermissionChange(UUIDPrimaryKeyMixin, Base):
    """Append-only history of every change to a usage right."""

    __tablename__ = "permission_changes"
    __table_args__ = (
        CheckConstraint(_ONE_SUBJECT, name="exactly_one_subject"),
        CheckConstraint("length(btrim(reason)) > 0", name="reason_present"),
        # Granting a right (allowed / conditional) always cites evidence.
        CheckConstraint(
            "new_status NOT IN ('allowed', 'conditional') OR evidence_id IS NOT NULL",
            name="grant_requires_evidence",
        ),
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    permission: Mapped[PermissionKind] = mapped_column(str_enum(PermissionKind, "permission_kind"))
    previous_status: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "permission_previous_status")
    )
    new_status: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "permission_new_status")
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("license_evidence.id", ondelete="RESTRICT")
    )
    changed_by: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminApiToken(UUIDPrimaryKeyMixin, Base):
    """Administrative API credential. Only the SHA-256 of the token is stored."""

    __tablename__ = "admin_api_tokens"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_sha256"),
        CheckConstraint("length(btrim(name)) > 0", name="name_present"),
    )

    name: Mapped[str] = mapped_column(String(120), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[AdminRole] = mapped_column(str_enum(AdminRole, "admin_role"))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
