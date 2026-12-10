"""SQLAlchemy models. Importing this package registers every table on ``Base.metadata``."""

from app.models.exam import Exam, ExamSection, ExamVersion, Subject, Topic, exam_subjects
from app.models.resource import (
    ResourceAcquisition,
    ResourceLicense,
    ResourceRecord,
    Source,
    VerificationRecord,
)

__all__ = [
    "Exam",
    "ExamSection",
    "ExamVersion",
    "ResourceAcquisition",
    "ResourceLicense",
    "ResourceRecord",
    "Source",
    "Subject",
    "Topic",
    "VerificationRecord",
    "exam_subjects",
]
