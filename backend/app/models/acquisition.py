"""Phase 1.3 & 1.4 models: acquisition jobs, versioned artifacts, processing jobs,
processed documents, and structured document segments.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import (
    ContentLanguage,
    ContentOrigin,
    JobStatus,
    JobTrigger,
    ProcessingStatus,
    SegmentKind,
)
from app.models.resource import ResourceAcquisition, ResourceRecord

_SHA256_CHECK = "~ '^[0-9a-f]{64}$'"


class AcquisitionJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Queued or executing acquisition job for a single rights-cleared resource."""

    __tablename__ = "acquisition_jobs"
    __table_args__ = (
        Index(
            "uq_acquisition_jobs_active_per_resource",
            "resource_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_acquisition_jobs_status_due", "status", "next_attempt_at"),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="attempts_range"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        CheckConstraint(
            "status <> 'running' OR (locked_by IS NOT NULL AND locked_at IS NOT NULL)",
            name="running_requires_lock",
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "acquisition_job_status"),
        default=JobStatus.QUEUED,
        server_default=JobStatus.QUEUED.value,
    )
    trigger: Mapped[JobTrigger] = mapped_column(
        str_enum(JobTrigger, "acquisition_job_trigger"),
        default=JobTrigger.MANUAL,
        server_default=JobTrigger.MANUAL.value,
    )
    force_refresh: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    requested_by: Mapped[str] = mapped_column(String(120))
    retry_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("acquisition_jobs.id", ondelete="SET NULL")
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

    resource: Mapped[ResourceRecord] = relationship()


class ResourceArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A stored, integrity-verified (or quarantined) version of an acquired resource."""

    __tablename__ = "resource_artifacts"
    __table_args__ = (
        UniqueConstraint("resource_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("byte_size >= 0", name="byte_size_non_negative"),
        CheckConstraint(f"content_checksum {_SHA256_CHECK}", name="checksum_sha256"),
        Index(
            "uq_resource_artifacts_one_current",
            "resource_id",
            unique=True,
            postgresql_where=text("is_current AND NOT quarantined"),
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    acquisition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_acquisitions.id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    content_checksum: Mapped[str] = mapped_column(String(64), index=True)
    byte_size: Mapped[int] = mapped_column(BigInteger)
    file_kind: Mapped[str] = mapped_column(String(40))
    mime_type: Mapped[str | None] = mapped_column(String(200))
    storage_path: Mapped[str] = mapped_column(String(1000))
    quarantined: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    quarantine_reason: Mapped[str | None] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    verified_integrity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_etag: Mapped[str | None] = mapped_column(String(300))
    source_last_modified: Mapped[str | None] = mapped_column(String(100))
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    resource: Mapped[ResourceRecord] = relationship()
    acquisition: Mapped[ResourceAcquisition] = relationship()


class ProcessingJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Queued or running content-preprocessing job for an acquired resource."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index(
            "uq_processing_jobs_active_per_resource",
            "resource_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_processing_jobs_status_due", "status", "next_attempt_at"),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="attempts_range"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_artifacts.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "processing_job_status"),
        default=JobStatus.QUEUED,
        server_default=JobStatus.QUEUED.value,
    )
    processor_version: Mapped[str] = mapped_column(String(40))
    force: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    requested_by: Mapped[str] = mapped_column(String(120))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("3"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(120))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    resource: Mapped[ResourceRecord] = relationship()
    artifact: Mapped[ResourceArtifact] = relationship()


class ProcessedDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned extracted document text and quality metadata for one resource artifact."""

    __tablename__ = "processed_documents"
    __table_args__ = (
        CheckConstraint(f"content_checksum {_SHA256_CHECK}", name="checksum_sha256"),
        CheckConstraint(
            "text_checksum IS NULL OR text_checksum ~ '^[0-9a-f]{64}$'",
            name="text_checksum_sha256",
        ),
        CheckConstraint("word_count >= 0 AND char_count >= 0", name="counts_non_negative"),
        CheckConstraint(
            "quality_score >= 0.0 AND quality_score <= 1.0", name="quality_score_range"
        ),
        Index(
            "uq_processed_documents_one_current",
            "resource_id",
            unique=True,
            postgresql_where=text("is_current AND status IN ('succeeded', 'needs_ocr')"),
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resource_artifacts.id", ondelete="RESTRICT"), index=True
    )
    processing_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[ProcessingStatus] = mapped_column(
        str_enum(ProcessingStatus, "processed_document_status")
    )
    content_origin: Mapped[ContentOrigin] = mapped_column(
        str_enum(ContentOrigin, "processed_document_origin"),
        default=ContentOrigin.EXTRACTED,
        server_default=ContentOrigin.EXTRACTED.value,
    )
    extractor_name: Mapped[str] = mapped_column(String(80))
    content_checksum: Mapped[str] = mapped_column(String(64), index=True)
    text_checksum: Mapped[str | None] = mapped_column(String(64))
    shingle_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    language: Mapped[ContentLanguage] = mapped_column(
        str_enum(ContentLanguage, "processed_document_language"),
        default=ContentLanguage.UNKNOWN,
        server_default=ContentLanguage.UNKNOWN.value,
    )
    page_count: Mapped[int | None] = mapped_column(Integer)
    word_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    char_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    bangla_char_ratio: Mapped[float] = mapped_column(Float, server_default=text("0.0"))
    quality_score: Mapped[float] = mapped_column(Float, server_default=text("0.0"))
    quality_flags: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    needs_ocr: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_scanned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    structured_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    resource: Mapped[ResourceRecord] = relationship()
    artifact: Mapped[ResourceArtifact] = relationship()
    segments: Mapped[list[DocumentSegment]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentSegment.position",
    )


class DocumentSegment(UUIDPrimaryKeyMixin, Base):
    """A structured segment (heading, passage, question, answer, table) of a processed document."""

    __tablename__ = "document_segments"
    __table_args__ = (
        UniqueConstraint("document_id", "position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("page_number IS NULL OR page_number >= 1", name="page_number_positive"),
        CheckConstraint(f"content_checksum {_SHA256_CHECK}", name="checksum_sha256"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processed_documents.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    segment_type: Mapped[SegmentKind] = mapped_column(
        str_enum(SegmentKind, "document_segment_kind"), index=True
    )
    heading: Mapped[str | None] = mapped_column(String(500))
    page_number: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[ContentLanguage] = mapped_column(
        str_enum(ContentLanguage, "document_segment_language"),
        default=ContentLanguage.UNKNOWN,
        server_default=ContentLanguage.UNKNOWN.value,
    )
    content: Mapped[str] = mapped_column(Text)
    normalized_content: Mapped[str] = mapped_column(Text)
    content_checksum: Mapped[str] = mapped_column(String(64), index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[ProcessedDocument] = relationship(back_populates="segments")
