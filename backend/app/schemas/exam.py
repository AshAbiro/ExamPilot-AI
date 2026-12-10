"""Public API schemas for the examination registry."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    AvailabilityStatus,
    ExamCategory,
    MetadataVerificationStatus,
    RecordOrigin,
)


class SourceReference(BaseModel):
    """A citation supporting exam metadata (also used to validate seed files)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    url: str = Field(pattern=r"^https://", max_length=1000)
    retrieved_on: date


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    name_bn: str | None


class ExamSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    position: int
    duration_minutes: int | None
    duration_notes: str | None
    question_count: int | None
    description: str | None
    verification_status: MetadataVerificationStatus
    source_url: str | None


class ExamVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_label: str
    is_current: bool
    effective_from: date | None
    effective_to: date | None
    verification_status: MetadataVerificationStatus
    source_url: str | None
    notes: str | None
    sections: list[ExamSectionOut]


class ExamSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    short_name: str | None
    family: str
    provider_name: str
    official_website: str
    category: ExamCategory
    supported_languages: list[str]
    verification_status: MetadataVerificationStatus
    availability_status: AvailabilityStatus
    record_origin: RecordOrigin = Field(
        description="development_seed records are illustrative registry metadata for local "
        "development, not production content."
    )


class ExamDetail(ExamSummary):
    description: str | None
    verification_notes: str | None
    source_references: list[SourceReference]
    subjects: list[SubjectOut]
    current_version: ExamVersionOut | None
    versions: list[ExamVersionOut]
