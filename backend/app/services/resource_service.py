"""Public resource-registry use cases (metadata only, visibility-filtered)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.resource import ResourceRecord
from app.repositories.resource_repository import ResourceFilters, ResourceRepository
from app.schemas.common import Page, PageParams
from app.schemas.resource import LicenseBrief, ResourceDetail, ResourceSummary, SourceBrief
from app.services.resource_policy import (
    PUBLIC_DISPLAY_PERMISSIONS,
    PUBLIC_VISIBLE_STATUSES,
    is_public_question_bank_eligible,
)


class ResourceService:
    def __init__(self, session: Session) -> None:
        self._repo = ResourceRepository(session)

    def list_public(self, filters: ResourceFilters, params: PageParams) -> Page[ResourceSummary]:
        if (
            filters.verification_status is not None
            and filters.verification_status not in PUBLIC_VISIBLE_STATUSES
        ):
            # Hidden statuses are indistinguishable from "no results".
            return Page[ResourceSummary].build([], 0, params)
        rows, total = self._repo.list(
            filters,
            visible=PUBLIC_VISIBLE_STATUSES,
            display=PUBLIC_DISPLAY_PERMISSIONS,
            offset=params.offset,
            limit=params.page_size,
        )
        return Page[ResourceSummary].build([_to_summary(r) for r in rows], total, params)

    def get_public(self, resource_id: uuid.UUID) -> ResourceDetail:
        record = self._repo.get(
            resource_id, visible=PUBLIC_VISIBLE_STATUSES, display=PUBLIC_DISPLAY_PERMISSIONS
        )
        if record is None:
            raise NotFoundError("Resource was not found.")
        summary = _to_summary(record)
        return ResourceDetail(
            **summary.model_dump(),
            license=LicenseBrief.model_validate(record.license) if record.license else None,
            subject_slug=record.subject.slug if record.subject else None,
            exam_version_label=record.exam_version.version_label if record.exam_version else None,
            curriculum_version=record.curriculum_version,
            content_checksum=record.content_checksum,
            public_question_bank_eligible=is_public_question_bank_eligible(record),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


def _to_summary(record: ResourceRecord) -> ResourceSummary:
    return ResourceSummary(
        id=record.id,
        title=record.title,
        description=record.description,
        source=SourceBrief.model_validate(record.source),
        source_url=record.source_url,
        resource_category=record.resource_category,
        exam_slug=record.exam.slug if record.exam else None,
        exam_codes=list(record.exam_codes),
        subject_codes=list(record.subject_codes),
        language=record.language,
        publication_date=record.publication_date,
        retrieval_date=record.retrieval_date,
        license_status=record.license_status,
        commercial_use_status=record.commercial_use_status,
        redistribution_status=record.redistribution_status,
        ai_training_status=record.ai_training_status,
        verification_status=record.verification_status,
        acquisition_status=record.acquisition_status,
        record_origin=record.record_origin,
    )
