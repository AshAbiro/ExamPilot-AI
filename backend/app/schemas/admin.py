"""Administrative API schemas (authenticated, role-checked endpoints only)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import (
    AdminRole,
    ChangeStatus,
    ChangeType,
    ClassificationDimension,
    ConfidenceLevel,
    ContentLanguage,
    CrawlPolicy,
    DiscoveryFrequency,
    DiscoveryMethod,
    EventOutcome,
    EvidenceType,
    JobStatus,
    JobTrigger,
    LicenseStatus,
    LinkCheckStatus,
    PermissionKind,
    PermissionStatus,
    RecordOrigin,
    ResourceCategory,
    ReviewStatus,
    RobotsStatus,
    RunStatus,
    SourceAuthority,
    SourceCategory,
)

Reason = Annotated[str, Field(min_length=3, max_length=2000)]


class AdminIdentity(BaseModel):
    name: str
    role: AdminRole


# ---------------------------------------------------------------- sources
class AdminSource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    organization: str
    base_url: str
    canonical_url: str | None
    category: SourceCategory
    authority_level: SourceAuthority
    exam_codes: list[str]
    subject_codes: list[str]
    languages: list[str]
    review_status: ReviewStatus
    link_check_status: LinkCheckStatus
    license_verification_status: LicenseStatus
    metadata_collection_status: PermissionStatus
    commercial_use_status: PermissionStatus
    redistribution_status: PermissionStatus
    ai_training_status: PermissionStatus
    requires_manual_approval: bool
    is_potential_licensing_partner: bool
    crawl_policy: CrawlPolicy
    approved_domains: list[str]
    discovery_methods: list[str]
    discovery_enabled: bool
    discovery_frequency: DiscoveryFrequency
    robots_status: RobotsStatus
    suspended_at: datetime | None
    suspension_reason: str | None
    last_attempted_check_at: datetime | None
    last_successful_check_at: datetime | None
    next_check_at: datetime | None
    consecutive_failures: int
    total_checks: int
    successful_checks: int


class AdminSourceDetail(AdminSource):
    description: str | None
    terms_url: str | None
    licensing_url: str | None
    licensing_notes: str | None
    notes: str | None
    review_notes: str | None
    discovery_config: dict[str, object]


class QualityIndicatorOut(BaseModel):
    dimension: str
    level: str
    reasons: list[str]


class QualityReport(BaseModel):
    source: str
    indicators: list[QualityIndicatorOut]
    note: str = (
        "Indicators describe reliability and completeness only. They are not evidence "
        "of permission to use any content."
    )


class SuspendRequest(BaseModel):
    reason: Reason


# ---------------------------------------------------------------- jobs and runs
class JobCreate(BaseModel):
    dry_run: bool = False
    max_pages: int = Field(default=50, ge=1, le=1000)


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    status: JobStatus
    trigger: JobTrigger
    dry_run: bool
    max_pages: int
    requested_by: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime | None
    cancel_requested: bool
    created_at: datetime
    finished_at: datetime | None
    last_error: str | None


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    job_id: uuid.UUID | None
    status: RunStatus
    dry_run: bool
    methods: list[str]
    initiated_by: str
    started_at: datetime
    finished_at: datetime | None
    complete: bool
    pages_fetched: int
    requests_made: int
    items_found: int
    resources_created: int
    resources_updated: int
    resources_unchanged: int
    duplicates: int
    errors: int
    changes_detected: int
    error_summary: str | None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: str
    outcome: EventOutcome
    url: str | None
    http_status: int | None
    error_code: str | None
    detail: str | None
    created_at: datetime


class RunDetail(RunOut):
    events: list[EventOut]
    events_truncated: bool


# ---------------------------------------------------------------- resources
class ClassificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dimension: ClassificationDimension
    value: str
    confidence: ConfidenceLevel
    evidence: list[str]
    classifier: str


class AdminResource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    source_id: uuid.UUID
    source_url: str
    resource_category: ResourceCategory
    language: ContentLanguage
    exam_codes: list[str]
    subject_codes: list[str]
    classification_confidence: ConfidenceLevel
    verification_status: ReviewStatus
    license_status: LicenseStatus
    public_display_status: PermissionStatus
    record_origin: RecordOrigin
    discovery_method: DiscoveryMethod | None
    first_seen_at: datetime | None
    last_seen_at: datetime | None
    missing_since: datetime | None
    possible_duplicate_of_id: uuid.UUID | None


class AdminResourceDetail(AdminResource):
    description: str | None
    discovered_url: str | None
    final_url: str | None
    external_id: str | None
    publication_date: date | None
    http_status: int | None
    content_type: str | None
    declared_license: str | None
    review_notes: str | None
    metadata_discovery_status: PermissionStatus
    download_status: PermissionStatus
    internal_processing_status: PermissionStatus
    storage_status: PermissionStatus
    commercial_use_status: PermissionStatus
    redistribution_status: PermissionStatus
    derivative_works_status: PermissionStatus
    ai_training_status: PermissionStatus
    rights_expires_at: datetime | None
    classifications: list[ClassificationOut]
    snapshot_count: int


class ReviewRequest(BaseModel):
    new_status: ReviewStatus
    notes: Reason
    evidence_url: str | None = Field(default=None, pattern=r"^https?://", max_length=2000)


class QuarantineRequest(BaseModel):
    reason: Reason


# ---------------------------------------------------------------- rights
class EvidenceCreate(BaseModel):
    source_slug: str | None = Field(default=None, max_length=80)
    resource_id: uuid.UUID | None = None
    evidence_type: EvidenceType
    summary: Reason
    url: str | None = Field(default=None, pattern=r"^https?://", max_length=2000)
    license_identifier: str | None = Field(default=None, max_length=80)
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _one_subject(self) -> EvidenceCreate:
        if (self.source_slug is None) == (self.resource_id is None):
            raise ValueError("give exactly one of source_slug or resource_id")
        return self


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID | None
    resource_id: uuid.UUID | None
    evidence_type: EvidenceType
    url: str | None
    summary: str
    recorded_by: str
    recorded_at: datetime
    verified: bool
    verified_by: str | None
    verified_at: datetime | None
    expires_at: datetime | None


class PermissionUpdate(BaseModel):
    source_slug: str | None = Field(default=None, max_length=80)
    resource_id: uuid.UUID | None = None
    permission: PermissionKind
    new_status: Literal["unknown", "allowed", "not_allowed", "conditional", "pending_review"]
    reason: Reason
    evidence_id: uuid.UUID | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _one_subject(self) -> PermissionUpdate:
        if (self.source_slug is None) == (self.resource_id is None):
            raise ValueError("give exactly one of source_slug or resource_id")
        return self


class PermissionChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID | None
    resource_id: uuid.UUID | None
    permission: PermissionKind
    previous_status: PermissionStatus
    new_status: PermissionStatus
    evidence_id: uuid.UUID | None
    changed_by: str
    reason: str
    expires_at: datetime | None
    created_at: datetime


# ---------------------------------------------------------------- change events
class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    resource_id: uuid.UUID | None
    run_id: uuid.UUID | None
    change_type: ChangeType
    old_value: str | None
    new_value: str | None
    requires_verification: bool
    status: ChangeStatus
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_notes: str | None
    created_at: datetime


class ChangeReview(BaseModel):
    status: Literal["acknowledged", "dismissed"]
    notes: Reason


# ---------------------------------------------------------------- statistics
class DiscoveryStats(BaseModel):
    """Counts straight from the database. Nothing is estimated."""

    registered_sources: int
    sources_with_discovery_config: int
    sources_discovery_enabled: int
    sources_successfully_checked: int
    sources_failing: int
    suspended_sources: int
    resource_records: int
    resources_by_status: dict[str, int]
    publicly_visible_resources: int
    restricted_resources: int
    possible_duplicates: int
    open_changes_requiring_verification: int
    runs_by_status: dict[str, int]
    jobs_by_status: dict[str, int]


class RegistrationOut(BaseModel):
    """Result of registering one resource by hand. Metadata only; rights stay unknown."""

    run_id: uuid.UUID
    status: RunStatus
    dry_run: bool
    created: int
    updated: int
    unchanged: int
    cross_source_duplicates: int
    changes_detected: int
    would_create: int


class AcquisitionJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resource_id: uuid.UUID
    status: JobStatus
    trigger: JobTrigger
    force_refresh: bool
    requested_by: str
    attempts: int
    max_attempts: int
    cancel_requested: bool
    created_at: datetime
    finished_at: datetime | None
    last_error: str | None


class AcquisitionOutcomeOut(BaseModel):
    resource_id: uuid.UUID
    acquisition_id: uuid.UUID
    status: str
    artifact_id: uuid.UUID | None = None
    content_checksum: str | None = None
    byte_size: int | None = None
    quarantined: bool = False
    reused_existing: bool = False
    error_code: str | None = None
    error_message: str | None = None


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resource_id: uuid.UUID
    acquisition_id: uuid.UUID
    version: int
    content_checksum: str
    byte_size: int
    file_kind: str
    mime_type: str | None
    storage_path: str
    quarantined: bool
    quarantine_reason: str | None
    is_current: bool
    verified_integrity_at: datetime | None
    created_at: datetime


class ProcessingOutcomeOut(BaseModel):
    resource_id: uuid.UUID
    document_id: uuid.UUID
    status: str
    segment_count: int
    skipped_unchanged: bool = False
    needs_ocr: bool = False
    quality_score: float = 0.0
    error_code: str | None = None
    error_message: str | None = None


class ManualUploadRequest(BaseModel):
    content_base64: str = Field(min_length=1, max_length=40_000_000)
    content_type: str | None = Field(default=None, max_length=200)


class ProcessedDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resource_id: uuid.UUID
    artifact_id: uuid.UUID
    processing_version: str
    status: str
    extractor_name: str
    content_checksum: str
    language: str
    page_count: int | None
    word_count: int
    char_count: int
    bangla_char_ratio: float
    quality_score: float
    quality_flags: list[str]
    needs_ocr: bool
    is_scanned: bool
    is_current: bool
    processed_at: datetime
