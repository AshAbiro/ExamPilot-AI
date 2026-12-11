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
    # Created by automated metadata discovery (Phase 1.2).
    DISCOVERY = "discovery"


class ContentLanguage(StrEnum):
    ENGLISH = "en"
    BANGLA = "bn"
    MIXED = "mixed"
    OTHER = "other"
    # Phase 1.2: automatically discovered records whose language is not known.
    UNKNOWN = "unknown"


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
    """State of one usage right. Deny by default: only ALLOWED grants the right.

    Phase 1.2 rights states map to these values: Unknown = ``unknown``,
    Permitted = ``allowed``, Restricted = ``conditional`` (permitted only under
    recorded conditions), Prohibited = ``not_allowed``, Pending review =
    ``pending_review``, Permission expired = ``expired``.
    """

    UNKNOWN = "unknown"
    ALLOWED = "allowed"
    NOT_ALLOWED = "not_allowed"
    CONDITIONAL = "conditional"
    PENDING_REVIEW = "pending_review"
    EXPIRED = "expired"


class PermissionKind(StrEnum):
    """The independently tracked usage rights of a source or resource."""

    METADATA_DISCOVERY = "metadata_discovery"
    DOWNLOAD = "download"
    INTERNAL_PROCESSING = "internal_processing"
    STORAGE = "storage"
    COMMERCIAL_USE = "commercial_use"
    REDISTRIBUTION = "redistribution"
    DERIVATIVE_WORKS = "derivative_works"
    AI_TRAINING = "ai_training"
    PUBLIC_DISPLAY = "public_display"


class ResourceCategory(StrEnum):
    SAMPLE_QUESTIONS = "sample_questions"
    PAST_PAPER = "past_paper"  # question papers from previous sittings
    SYLLABUS = "syllabus"
    EXAM_GUIDE = "exam_guide"  # official exam specification or format guide
    TEXTBOOK = "textbook"
    DATASET = "dataset"
    AUDIO = "audio"
    ARTICLE = "article"  # educational article
    REFERENCE = "reference"
    OTHER = "other"
    # Phase 1.2 resource types.
    PROSPECTUS = "prospectus"
    ADMISSION_CIRCULAR = "admission_circular"
    EXAM_NOTICE = "exam_notice"
    MARKING_SCHEME = "marking_scheme"
    ASSESSMENT_RUBRIC = "assessment_rubric"
    STUDY_GUIDE = "study_guide"
    RESEARCH_PAPER = "research_paper"
    TRANSCRIPT = "transcript"
    VIDEO = "video"
    IMAGE = "image"
    STATISTICAL_DATASET = "statistical_dataset"
    VOCABULARY_RESOURCE = "vocabulary_resource"
    UNKNOWN = "unknown"


class SourceCategory(StrEnum):
    """Registry grouping of sources (Phase 1.2 source directory categories)."""

    ENGLISH_PROFICIENCY = "english_proficiency"
    UNIVERSITY_ADMISSION = "university_admission"
    NATIONAL_ACADEMIC = "national_academic"
    GOVERNMENT_EMPLOYMENT = "government_employment"
    INTERNATIONAL_EXAM = "international_exam"
    PROFESSIONAL_EXAM = "professional_exam"
    OPEN_EDUCATIONAL_RESOURCE = "open_educational_resource"
    RESEARCH_DATASET = "research_dataset"
    CURRENT_AFFAIRS = "current_affairs"
    COMMERCIAL_PLATFORM = "commercial_platform"
    OTHER = "other"


class SourceAuthority(StrEnum):
    """Who publishes the source. Authority says nothing about usage rights."""

    OFFICIAL_EXAM_BODY = "official_exam_body"
    GOVERNMENT = "government"
    ACADEMIC_INSTITUTION = "academic_institution"
    INTERNATIONAL_ORGANIZATION = "international_organization"
    RESEARCH_PUBLISHER = "research_publisher"
    OPEN_COMMUNITY = "open_community"
    NEWS_AGENCY = "news_agency"
    COMMERCIAL = "commercial"
    UNKNOWN = "unknown"


class CrawlPolicy(StrEnum):
    """Which automated discovery methods a source permits (set in the registry).

    ``none``: no automated requests except the registry link check.
    ``api_only``: documented public metadata APIs (GitHub, Hugging Face).
    ``feeds_and_sitemaps``: API + RSS/Atom feeds + sitemaps + listed direct URLs.
    ``bounded_links``: all of the above + bounded same-site link discovery.
    """

    NONE = "none"
    API_ONLY = "api_only"
    FEEDS_AND_SITEMAPS = "feeds_and_sitemaps"
    BOUNDED_LINKS = "bounded_links"


class RobotsStatus(StrEnum):
    UNKNOWN = "unknown"
    ALLOWED = "allowed"
    PARTIALLY_ALLOWED = "partially_allowed"
    DISALLOWED = "disallowed"
    UNAVAILABLE = "unavailable"


class DiscoveryFrequency(StrEnum):
    MANUAL = "manual"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class DiscoveryMethod(StrEnum):
    DIRECT_URL = "direct_url"
    SITEMAP = "sitemap"
    FEED = "feed"
    HTML_LINKS = "html_links"
    GITHUB_REPOSITORY = "github_repository"
    HUGGINGFACE_DATASET = "huggingface_dataset"
    MANUAL = "manual"
    STRUCTURED_IMPORT = "structured_import"


class ConfidenceLevel(StrEnum):
    """Coarse classification confidence. Deliberately not a percentage."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ClassificationDimension(StrEnum):
    EXAM = "exam"
    SUBJECT = "subject"
    RESOURCE_TYPE = "resource_type"
    LANGUAGE = "language"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobTrigger(StrEnum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"
    RETRY = "retry"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EventOutcome(StrEnum):
    SUCCEEDED = "succeeded"
    NOT_MODIFIED = "not_modified"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class ChangeType(StrEnum):
    NEW_RESOURCE = "new_resource"
    REMOVED = "removed"
    REAPPEARED = "reappeared"
    TITLE_CHANGED = "title_changed"
    DESCRIPTION_CHANGED = "description_changed"
    PUBLICATION_DATE_CHANGED = "publication_date_changed"
    REDIRECT_CHANGED = "redirect_changed"
    ETAG_CHANGED = "etag_changed"
    LAST_MODIFIED_CHANGED = "last_modified_changed"
    LICENSE_REFERENCE_CHANGED = "license_reference_changed"


class ChangeStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISMISSED = "dismissed"


class EvidenceType(StrEnum):
    TERMS_OF_USE = "terms_of_use"
    LICENSE_FILE = "license_file"
    DATASET_CARD = "dataset_card"
    WRITTEN_PERMISSION = "written_permission"
    CONTRACT = "contract"
    PUBLIC_DOMAIN_STATEMENT = "public_domain_statement"
    OTHER = "other"


class AdminRole(StrEnum):
    """Roles of administrative API tokens, in increasing order of power."""

    VIEWER = "viewer"  # read admin views
    REVIEWER = "reviewer"  # + review decisions, rights, licence evidence
    OPERATOR = "operator"  # + discovery jobs, manual registration, source config
    ADMIN = "admin"  # everything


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


class ProcessingStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    NEEDS_OCR = "needs_ocr"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SegmentKind(StrEnum):
    HEADING = "heading"
    PASSAGE = "passage"
    QUESTION = "question"
    ANSWER = "answer"
    TABLE = "table"
    TRANSCRIPT_CUE = "transcript_cue"
    PARAGRAPH = "paragraph"
    METADATA = "metadata"


class ContentOrigin(StrEnum):
    EXTRACTED = "extracted"
    AI_GENERATED = "ai_generated"
    HUMAN_AUTHORED = "human_authored"


class UserRole(StrEnum):
    """Learner-app account roles. Administrative work uses admin API tokens instead."""

    LEARNER = "learner"


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"  # an administrator blocked sign-in


class ProficiencyLevel(StrEnum):
    UNKNOWN = "unknown"
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class StudyLanguage(StrEnum):
    EN = "en"
    BN = "bn"


class PracticeContentOrigin(StrEnum):
    """Where practice content came from. Shown to learners; never presented as official."""

    ORIGINAL = "original"  # written for ExamPilot by its own authors
    LICENSED_RESOURCE = "licensed_resource"  # derived from an approved, eligible resource
    AI_GENERATED = "ai_generated"  # produced by a model, then reviewed by a person


class ContentStatus(StrEnum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    RETIRED = "retired"


class QuestionType(StrEnum):
    MULTIPLE_CHOICE = "multiple_choice"
    MULTIPLE_SELECT = "multiple_select"
    TRUE_FALSE_NOT_GIVEN = "true_false_not_given"
    YES_NO_NOT_GIVEN = "yes_no_not_given"
    SHORT_ANSWER = "short_answer"
    SENTENCE_COMPLETION = "sentence_completion"
    MATCHING = "matching"
    NUMERIC = "numeric"


class AttemptMode(StrEnum):
    """How an attempt runs. Only ``practice`` reveals answers before submission."""

    PRACTICE = "practice"  # untimed; each answer is checked (and locked) as it is given
    TIMED = "timed"  # server-enforced deadline; results after submission
    MOCK = "mock"  # full-length timed run; results after submission
    DIAGNOSTIC = "diagnostic"  # untimed placement check; results after submission


class AttemptStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"  # by the learner, or automatically when the deadline passed


class WritingSubmissionStatus(StrEnum):
    """A learner's written response: editable as a draft, fixed once submitted."""

    DRAFT = "draft"
    SUBMITTED = "submitted"
