"""Resource registry: sources, licences, resource records and their audit trails.

Rights default to UNKNOWN and review status to DISCOVERED. A database CHECK
constraint makes it impossible to mark a resource APPROVED without verified
licence information and permission evidence, regardless of application code.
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
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import (
    AcquisitionAttemptStatus,
    AcquisitionStatus,
    ContentLanguage,
    LicenseCategory,
    LicenseStatus,
    LinkCheckStatus,
    PermissionStatus,
    RecordOrigin,
    ResourceCategory,
    ReviewStatus,
    SourceType,
)
from app.models.exam import SLUG_PATTERN, Exam, ExamVersion, Subject

_SHA256_CHECK = "~ '^[0-9a-f]{64}$'"


class Source(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A website or repository that may provide educational resources."""

    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(f"slug ~ '{SLUG_PATTERN}'", name="slug_format"),
        CheckConstraint("base_url ~ '^https://'", name="base_url_https"),
        CheckConstraint("country IS NULL OR country ~ '^[A-Z]{2}$'", name="country_iso2"),
        CheckConstraint(
            "NOT acquisition_allowed OR review_status = 'approved'",
            name="acquisition_requires_approval",
        ),
        CheckConstraint(
            "rate_limit_per_minute IS NULL OR rate_limit_per_minute BETWEEN 1 AND 600",
            name="rate_limit_range",
        ),
    )

    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    organization: Mapped[str] = mapped_column(String(300))
    base_url: Mapped[str] = mapped_column(String(500), unique=True)
    source_type: Mapped[SourceType] = mapped_column(str_enum(SourceType, "source_type"), index=True)
    is_potential_licensing_partner: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false")
    )
    country: Mapped[str | None] = mapped_column(String(2))
    languages: Mapped[list[str]] = mapped_column(
        ARRAY(String(8)), server_default=text("'{}'::varchar[]")
    )
    terms_url: Mapped[str | None] = mapped_column(String(1000))
    licensing_notes: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "source_review_status"),
        default=ReviewStatus.DISCOVERED,
        server_default=ReviewStatus.DISCOVERED.value,
    )
    # Future acquisition is opt-in per source and only possible after approval.
    acquisition_allowed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    rate_limit_per_minute: Mapped[int | None] = mapped_column(Integer)
    link_check_status: Mapped[LinkCheckStatus] = mapped_column(
        str_enum(LinkCheckStatus, "source_link_check_status"),
        default=LinkCheckStatus.UNCHECKED,
        server_default=LinkCheckStatus.UNCHECKED.value,
    )
    link_last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    record_origin: Mapped[RecordOrigin] = mapped_column(
        str_enum(RecordOrigin, "source_record_origin")
    )

    resources: Mapped[list[ResourceRecord]] = relationship(back_populates="source")


class ResourceLicense(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A licence or rights regime. Per-resource rights are still recorded separately."""

    __tablename__ = "resource_licenses"
    __table_args__ = (
        CheckConstraint("identifier ~ '^[A-Z0-9][A-Z0-9.\\-]*$'", name="identifier_format"),
    )

    identifier: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[LicenseCategory] = mapped_column(str_enum(LicenseCategory, "license_category"))
    url: Mapped[str | None] = mapped_column(String(1000))
    commercial_use: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "license_commercial_use"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    redistribution: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "license_redistribution"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    ai_training: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "license_ai_training"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    requires_attribution: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    notes: Mapped[str | None] = mapped_column(Text)


class ResourceRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Metadata and rights for one educational resource. Content is never stored here."""

    __tablename__ = "resource_records"
    __table_args__ = (
        CheckConstraint("source_url ~ '^https?://'", name="source_url_scheme"),
        CheckConstraint(
            f"content_checksum IS NULL OR content_checksum {_SHA256_CHECK}", name="checksum_sha256"
        ),
        CheckConstraint(
            "verification_status <> 'approved' OR ("
            "license_status = 'verified' AND license_id IS NOT NULL "
            "AND permission_evidence IS NOT NULL AND length(btrim(permission_evidence)) > 0)",
            name="approved_requires_verified_rights",
        ),
        CheckConstraint(
            "acquisition_status <> 'acquired' OR content_checksum IS NOT NULL",
            name="acquired_requires_checksum",
        ),
        CheckConstraint(
            "publication_date IS NULL OR retrieval_date IS NULL "
            "OR publication_date <= retrieval_date",
            name="publication_before_retrieval",
        ),
        Index(
            "uq_resource_records_content_checksum",
            "content_checksum",
            unique=True,
            postgresql_where=text("content_checksum IS NOT NULL"),
        ),
    )

    title: Mapped[str] = mapped_column(String(500))
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    # Normalised URL (see data_pipeline.acquisition.url_policy.normalize_url); unique.
    source_url: Mapped[str] = mapped_column(String(2000), unique=True)
    resource_category: Mapped[ResourceCategory] = mapped_column(
        str_enum(ResourceCategory, "resource_category")
    )
    exam_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exams.id", ondelete="SET NULL"), index=True
    )
    exam_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exam_versions.id", ondelete="SET NULL"), index=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    language: Mapped[ContentLanguage] = mapped_column(
        str_enum(ContentLanguage, "resource_language"), index=True
    )
    publication_date: Mapped[date | None] = mapped_column(Date)
    retrieval_date: Mapped[date | None] = mapped_column(Date)
    content_checksum: Mapped[str | None] = mapped_column(String(64))
    license_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_licenses.id", ondelete="RESTRICT"), index=True
    )
    license_status: Mapped[LicenseStatus] = mapped_column(
        str_enum(LicenseStatus, "resource_license_status"),
        default=LicenseStatus.UNKNOWN,
        server_default=LicenseStatus.UNKNOWN.value,
    )
    permission_evidence: Mapped[str | None] = mapped_column(Text)
    commercial_use_status: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "resource_commercial_use_status"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    redistribution_status: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "resource_redistribution_status"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    ai_training_status: Mapped[PermissionStatus] = mapped_column(
        str_enum(PermissionStatus, "resource_ai_training_status"),
        default=PermissionStatus.UNKNOWN,
        server_default=PermissionStatus.UNKNOWN.value,
    )
    verification_status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "resource_verification_status"),
        default=ReviewStatus.DISCOVERED,
        server_default=ReviewStatus.DISCOVERED.value,
        index=True,
    )
    acquisition_status: Mapped[AcquisitionStatus] = mapped_column(
        str_enum(AcquisitionStatus, "resource_acquisition_status"),
        default=AcquisitionStatus.NOT_ACQUIRED,
        server_default=AcquisitionStatus.NOT_ACQUIRED.value,
    )
    review_notes: Mapped[str | None] = mapped_column(Text)
    curriculum_version: Mapped[str | None] = mapped_column(String(120))
    record_origin: Mapped[RecordOrigin] = mapped_column(
        str_enum(RecordOrigin, "resource_record_origin")
    )

    source: Mapped[Source] = relationship(back_populates="resources")
    exam: Mapped[Exam | None] = relationship()
    exam_version: Mapped[ExamVersion | None] = relationship()
    subject: Mapped[Subject | None] = relationship()
    license: Mapped[ResourceLicense | None] = relationship()
    acquisitions: Mapped[list[ResourceAcquisition]] = relationship(back_populates="resource")
    verification_records: Mapped[list[VerificationRecord]] = relationship(
        back_populates="resource", order_by="VerificationRecord.created_at"
    )


class ResourceAcquisition(UUIDPrimaryKeyMixin, Base):
    """Append-only audit log of acquisition attempts (Phase 1.3 will write these)."""

    __tablename__ = "resource_acquisitions"
    __table_args__ = (
        CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599", name="http_status_range"
        ),
        CheckConstraint("byte_size IS NULL OR byte_size >= 0", name="byte_size_non_negative"),
        CheckConstraint(
            f"content_checksum IS NULL OR content_checksum {_SHA256_CHECK}", name="checksum_sha256"
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at", name="completion_after_start"
        ),
    )

    # RESTRICT: audit history must survive; archive a resource instead of deleting it.
    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[AcquisitionAttemptStatus] = mapped_column(
        str_enum(AcquisitionAttemptStatus, "acquisition_attempt_status")
    )
    requested_url: Mapped[str] = mapped_column(String(2000))
    final_url: Mapped[str | None] = mapped_column(String(2000))
    http_status: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(200))
    byte_size: Mapped[int | None] = mapped_column(BigInteger)
    content_checksum: Mapped[str | None] = mapped_column(String(64))
    storage_path: Mapped[str | None] = mapped_column(String(1000))
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    initiated_by: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    resource: Mapped[ResourceRecord] = relationship(back_populates="acquisitions")


class VerificationRecord(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail of review decisions on a resource."""

    __tablename__ = "verification_records"
    __table_args__ = (
        CheckConstraint("length(btrim(decision_notes)) > 0", name="decision_notes_present"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    reviewer_id: Mapped[str] = mapped_column(String(120))
    previous_status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "verification_previous_status")
    )
    new_status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "verification_new_status")
    )
    license_status: Mapped[LicenseStatus] = mapped_column(
        str_enum(LicenseStatus, "verification_license_status")
    )
    decision_notes: Mapped[str] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    resource: Mapped[ResourceRecord] = relationship(back_populates="verification_records")
