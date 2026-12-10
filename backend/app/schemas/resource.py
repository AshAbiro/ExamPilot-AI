"""Public API schemas for resource records.

Deliberately excluded from public output: ``permission_evidence``,
``review_notes`` (internal reviewer material) and every discovery detail
(HTTP metadata, fingerprints, runs, classification evidence). Resource *content* is never
stored in these records, so it cannot be exposed.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import (
    AcquisitionStatus,
    ContentLanguage,
    LicenseCategory,
    LicenseStatus,
    PermissionStatus,
    RecordOrigin,
    ResourceCategory,
    ReviewStatus,
    SourceCategory,
    SourceType,
)


class SourceBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    organization: str
    source_type: SourceType
    category: SourceCategory


class LicenseBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    identifier: str
    name: str
    category: LicenseCategory


class ResourceSummary(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    source: SourceBrief
    source_url: str
    resource_category: ResourceCategory
    exam_slug: str | None
    exam_codes: list[str]
    subject_codes: list[str]
    language: ContentLanguage
    publication_date: date | None
    retrieval_date: date | None
    license_status: LicenseStatus
    commercial_use_status: PermissionStatus
    redistribution_status: PermissionStatus
    ai_training_status: PermissionStatus
    verification_status: ReviewStatus
    acquisition_status: AcquisitionStatus
    record_origin: RecordOrigin


class ResourceDetail(ResourceSummary):
    license: LicenseBrief | None
    subject_slug: str | None
    exam_version_label: str | None
    curriculum_version: str | None
    content_checksum: str | None
    public_question_bank_eligible: bool
    created_at: datetime
    updated_at: datetime
