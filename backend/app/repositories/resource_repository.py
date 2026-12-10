"""Data access for resource records."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload

from app.models.enums import (
    ContentLanguage,
    LicenseStatus,
    ResourceCategory,
    ReviewStatus,
)
from app.models.exam import Exam
from app.models.resource import ResourceRecord, Source


@dataclass(frozen=True, slots=True)
class ResourceFilters:
    exam_slug: str | None = None
    source_slug: str | None = None
    language: ContentLanguage | None = None
    category: ResourceCategory | None = None
    verification_status: ReviewStatus | None = None
    license_status: LicenseStatus | None = None


class ResourceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _filtered(
        self, filters: ResourceFilters, visible: Collection[ReviewStatus]
    ) -> Select[ResourceRecord]:
        stmt = select(ResourceRecord).where(ResourceRecord.verification_status.in_(list(visible)))
        if filters.exam_slug is not None:
            stmt = stmt.where(
                ResourceRecord.exam_id.in_(select(Exam.id).where(Exam.slug == filters.exam_slug))
            )
        if filters.source_slug is not None:
            stmt = stmt.where(
                ResourceRecord.source_id.in_(
                    select(Source.id).where(Source.slug == filters.source_slug)
                )
            )
        if filters.language is not None:
            stmt = stmt.where(ResourceRecord.language == filters.language)
        if filters.category is not None:
            stmt = stmt.where(ResourceRecord.resource_category == filters.category)
        if filters.verification_status is not None:
            stmt = stmt.where(ResourceRecord.verification_status == filters.verification_status)
        if filters.license_status is not None:
            stmt = stmt.where(ResourceRecord.license_status == filters.license_status)
        return stmt

    def list(
        self,
        filters: ResourceFilters,
        *,
        visible: Collection[ReviewStatus],
        offset: int,
        limit: int,
    ) -> tuple[Sequence[ResourceRecord], int]:
        base = self._filtered(filters, visible)
        total = self._session.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self._session.scalars(
            base.options(joinedload(ResourceRecord.source), joinedload(ResourceRecord.exam))
            .order_by(ResourceRecord.title, ResourceRecord.id)
            .offset(offset)
            .limit(limit)
        ).all()
        return rows, total

    def get(
        self, resource_id: uuid.UUID, *, visible: Collection[ReviewStatus]
    ) -> ResourceRecord | None:
        stmt = (
            select(ResourceRecord)
            .where(
                ResourceRecord.id == resource_id,
                ResourceRecord.verification_status.in_(list(visible)),
            )
            .options(
                joinedload(ResourceRecord.source),
                joinedload(ResourceRecord.exam),
                joinedload(ResourceRecord.exam_version),
                joinedload(ResourceRecord.subject),
                joinedload(ResourceRecord.license),
            )
        )
        return self._session.scalars(stmt).one_or_none()
