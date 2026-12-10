"""SQLAlchemy models. Importing this package registers every table on ``Base.metadata``."""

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
    "AdminApiToken",
    "ChangeEvent",
    "DiscoveryEvent",
    "DiscoveryJob",
    "DiscoveryRun",
    "Exam",
    "ExamSection",
    "ExamVersion",
    "LicenseEvidence",
    "PermissionChange",
    "ResourceAcquisition",
    "ResourceClassification",
    "ResourceLicense",
    "ResourceRecord",
    "ResourceSnapshot",
    "Source",
    "Subject",
    "Topic",
    "VerificationRecord",
    "exam_subjects",
]
