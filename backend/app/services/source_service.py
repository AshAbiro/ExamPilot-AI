"""Public source directory and taxonomy (descriptive metadata only)."""

from __future__ import annotations

from typing import Final

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.enums import ReviewStatus, SourceCategory
from app.models.resource import ResourceRecord, Source
from app.repositories.resource_repository import like_pattern
from app.schemas.common import Page, PageParams
from app.schemas.source import (
    SourceDetail,
    SourceSummary,
    TaxonomyExam,
    TaxonomyGroup,
    TaxonomyResponse,
    TaxonomySubject,
)
from app.services.resource_policy import PUBLIC_DISPLAY_PERMISSIONS, PUBLIC_VISIBLE_STATUSES
from data_pipeline.taxonomy import exam_taxonomy, subject_taxonomy

# Sources a reviewer rejected, restricted or archived are not listed publicly.
_PUBLIC_SOURCE_STATUSES: Final = (
    ReviewStatus.DISCOVERED,
    ReviewStatus.PENDING_REVIEW,
    ReviewStatus.APPROVED,
)
# Commercial platforms are registered for internal research, not as study sources.
_HIDDEN_CATEGORIES: Final = (SourceCategory.COMMERCIAL_PLATFORM,)


def _public_sources() -> Select[Source]:
    return select(Source).where(
        Source.review_status.in_(_PUBLIC_SOURCE_STATUSES),
        Source.category.not_in(_HIDDEN_CATEGORIES),
    )


class SourceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_public(
        self,
        params: PageParams,
        *,
        category: SourceCategory | None = None,
        exam: str | None = None,
        query: str | None = None,
    ) -> Page[SourceSummary]:
        stmt = _public_sources()
        if category is not None:
            stmt = stmt.where(Source.category == category)
        if exam is not None:
            stmt = stmt.where(Source.exam_codes.contains([exam]))
        if query:
            pattern = like_pattern(query)
            stmt = stmt.where(
                Source.name.ilike(pattern, escape="\\")
                | Source.organization.ilike(pattern, escape="\\")
            )
        total = self._session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self._session.scalars(
            stmt.order_by(Source.name, Source.slug).offset(params.offset).limit(params.page_size)
        ).all()
        return Page[SourceSummary].build(
            [SourceSummary.model_validate(r) for r in rows], total, params
        )

    def get_public(self, slug: str) -> SourceDetail:
        source = self._session.scalars(_public_sources().where(Source.slug == slug)).one_or_none()
        if source is None:
            raise NotFoundError("Source was not found.")
        count = self._session.scalar(
            select(func.count())
            .select_from(ResourceRecord)
            .where(
                ResourceRecord.source_id == source.id,
                ResourceRecord.verification_status.in_(list(PUBLIC_VISIBLE_STATUSES)),
                ResourceRecord.public_display_status.in_(list(PUBLIC_DISPLAY_PERMISSIONS)),
            )
        )
        return SourceDetail(
            **SourceSummary.model_validate(source).model_dump(),
            description=source.description,
            geographic_relevance=list(source.geographic_relevance),
            terms_url=source.terms_url,
            licensing_url=source.licensing_url,
            licensing_notes=source.licensing_notes,
            public_resource_count=count or 0,
        )


def taxonomy() -> TaxonomyResponse:
    exams = exam_taxonomy()
    return TaxonomyResponse(
        exam_groups=[
            TaxonomyGroup(code=g.code, name=g.name, name_bn=g.name_bn) for g in exams.groups
        ],
        exams=[TaxonomyExam(code=e.code, name=e.name, group=e.group) for e in exams.exams],
        subjects=[
            TaxonomySubject(code=s.code, name=s.name, name_bn=s.name_bn)
            for s in subject_taxonomy().subjects
        ],
    )
