"""Domain enumerations shared by models, schemas and services.

Values are persisted as strings; renaming a value requires a data migration.
"""

from __future__ import annotations

from enum import StrEnum


class ExamCategory(StrEnum):
    LANGUAGE_PROFICIENCY = "language_proficiency"
    UNIVERSITY_ADMISSION = "university_admission"
    SCHOOL_BOARD = "school_board"
    CIVIL_SERVICE = "civil_service"
    RECRUITMENT = "recruitment"
    STANDARDIZED_TEST = "standardized_test"
    PROFESSIONAL_CERTIFICATION = "professional_certification"
    CUSTOM = "custom"


class MetadataVerificationStatus(StrEnum):
    """How far exam metadata has been checked against authoritative sources."""

    UNVERIFIED = "unverified"
    PARTIALLY_VERIFIED = "partially_verified"
    VERIFIED = "verified"
    OUTDATED = "outdated"


class AvailabilityStatus(StrEnum):
    """Whether ExamPilot offers preparation content for an exam yet."""

    PLANNED = "planned"
    IN_DEVELOPMENT = "in_development"
    AVAILABLE = "available"
    RETIRED = "retired"


class RecordOrigin(StrEnum):
    DEVELOPMENT_SEED = "development_seed"
    CURATED = "curated"
    IMPORTED = "imported"


class ContentLanguage(StrEnum):
    ENGLISH = "en"
    BANGLA = "bn"
    MIXED = "mixed"
    OTHER = "other"


class SourceType(StrEnum):
    OFFICIAL_EXAM_PROVIDER = "official_exam_provider"
    EDUCATIONAL_INSTITUTION = "educational_institution"
    GOVERNMENT_ORGANIZATION = "government_organization"
    RESEARCH_DATASET_REPOSITORY = "research_dataset_repository"
    OPEN_EDUCATIONAL_RESOURCE = "open_educational_resource"
    COMMERCIAL_EDUCATIONAL_PROVIDER = "commercial_educational_provider"
    OTHER = "other"


class ReviewStatus(StrEnum):
    """Content review workflow status for sources and resource records."""

    DISCOVERED = "discovered"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    RESTRICTED = "restricted"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class LicenseCategory(StrEnum):
    OFFICIAL_REFERENCE = "official_reference"
    PUBLIC_DOMAIN = "public_domain"
    OPEN_LICENSE = "open_license"
    COMMERCIAL_LICENSE = "commercial_license"
    RESEARCH_ONLY = "research_only"
    USER_AUTHORIZED_PRIVATE = "user_authorized_private"
    COPYRIGHT_RESTRICTED = "copyright_restricted"
    UNKNOWN = "unknown"
    ORIGINAL_AI_ASSISTED = "original_ai_assisted"
    ORIGINAL_HUMAN_AUTHORED = "original_human_authored"


class LicenseStatus(StrEnum):
    """Whether the rights attached to a specific resource have been established."""

    UNKNOWN = "unknown"
    PENDING_REVIEW = "pending_review"
    VERIFIED = "verified"
    RESTRICTED = "restricted"
    REJECTED = "rejected"


class PermissionStatus(StrEnum):
    UNKNOWN = "unknown"
    ALLOWED = "allowed"
    NOT_ALLOWED = "not_allowed"
    CONDITIONAL = "conditional"


class ResourceCategory(StrEnum):
    SAMPLE_QUESTIONS = "sample_questions"
    PAST_PAPER = "past_paper"
    SYLLABUS = "syllabus"
    EXAM_GUIDE = "exam_guide"
    TEXTBOOK = "textbook"
    DATASET = "dataset"
    AUDIO = "audio"
    ARTICLE = "article"
    REFERENCE = "reference"
    OTHER = "other"


class AcquisitionStatus(StrEnum):
    """Resource-level acquisition state."""

    NOT_ACQUIRED = "not_acquired"
    METADATA_ONLY = "metadata_only"
    QUEUED = "queued"
    ACQUIRED = "acquired"
    FAILED = "failed"
    BLOCKED = "blocked"


class AcquisitionAttemptStatus(StrEnum):
    """Outcome of one acquisition attempt (audit log entry)."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class LinkCheckStatus(StrEnum):
    UNCHECKED = "unchecked"
    REACHABLE = "reachable"
    REDIRECTED = "redirected"
    UNREACHABLE = "unreachable"
    BLOCKED_BY_POLICY = "blocked_by_policy"
