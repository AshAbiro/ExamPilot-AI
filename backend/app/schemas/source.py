"""Public schemas for the source directory and the taxonomy.

Only descriptive fields are public. Crawl configuration, approved domains,
robots.txt state, health counters, internal notes and rights review state are
administrative and appear only in ``app.schemas.admin``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.models.enums import (
    LinkCheckStatus,
    ReviewStatus,
    SourceAuthority,
    SourceCategory,
    SourceType,
)


class SourceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    name: str
    organization: str
    base_url: str
    source_type: SourceType
    category: SourceCategory
    authority_level: SourceAuthority
    exam_codes: list[str]
    subject_codes: list[str]
    languages: list[str]
    country: str | None
    link_check_status: LinkCheckStatus
    # ExamPilot's own review of this directory entry; "discovered" = not yet verified.
    review_status: ReviewStatus


class SourceDetail(SourceSummary):
    description: str | None
    geographic_relevance: list[str]
    terms_url: str | None
    licensing_url: str | None
    licensing_notes: str | None
    # Approved, publicly displayable resources only.
    public_resource_count: int


class TaxonomyExam(BaseModel):
    code: str
    name: str
    group: str


class TaxonomyGroup(BaseModel):
    code: str
    name: str
    name_bn: str | None


class TaxonomySubject(BaseModel):
    code: str
    name: str
    name_bn: str | None


class TaxonomyResponse(BaseModel):
    exam_groups: list[TaxonomyGroup]
    exams: list[TaxonomyExam]
    subjects: list[TaxonomySubject]
