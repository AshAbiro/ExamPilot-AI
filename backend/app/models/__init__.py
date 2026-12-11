"""SQLAlchemy models. Importing this package registers every table on ``Base.metadata``."""

from app.models.account import User, UserProfile, UserSession
from app.models.acquisition import (
    AcquisitionJob,
    DocumentSegment,
    ProcessedDocument,
    ProcessingJob,
    ResourceArtifact,
)
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Passage, Question, QuestionOption
from app.models.discovery import (
    AdminApiToken,
    ChangeEvent,
    DiscoveryEvent,
    DiscoveryJob,
    DiscoveryRun,
    LicenseEvidence,
    PermissionChange,
    ResourceClassification,
    ResourceSnapshot,
)
from app.models.exam import Exam, ExamSection, ExamVersion, Subject, Topic, exam_subjects
from app.models.resource import (
    ResourceAcquisition,
    ResourceLicense,
    ResourceRecord,
    Source,
    VerificationRecord,
)

__all__ = [
    "AcquisitionJob",
    "AdminApiToken",
    "Attempt",
    "AttemptItem",
    "ChangeEvent",
    "DiscoveryEvent",
    "DiscoveryJob",
    "DiscoveryRun",
    "DocumentSegment",
    "Exam",
    "ExamSection",
    "ExamVersion",
    "LicenseEvidence",
    "Passage",
    "PermissionChange",
    "ProcessedDocument",
    "ProcessingJob",
    "Question",
    "QuestionOption",
    "ResourceAcquisition",
    "ResourceArtifact",
    "ResourceClassification",
    "ResourceLicense",
    "ResourceRecord",
    "ResourceSnapshot",
    "Source",
    "Subject",
    "Topic",
    "User",
    "UserProfile",
    "UserSession",
    "VerificationRecord",
    "exam_subjects",
]
