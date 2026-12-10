"""Data access for resource records."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.enums import (
    ContentLanguage,
    LicenseStatus,
    PermissionStatus,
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
    # Phase 1.2
    query: str | None = None
    subject_code: str | None = None
    organization: str | None = None


def like_pattern(text: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class ResourceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _filtered(
        self,
        filters: ResourceFilters,
        visible: Collection[ReviewStatus],
        display: Collection[PermissionStatus] | None,
    ) -> Select[ResourceRecord]:
        stmt = select(ResourceRecord).where(ResourceRecord.verification_status.in_(list(visible)))
        if display is not None:
            stmt = stmt.where(ResourceRecord.public_display_status.in_(list(display)))
        if filters.exam_slug is not None:
            stmt = stmt.where(
                or_(
                    ResourceRecord.exam_id.in_(
                        select(Exam.id).where(Exam.slug == filters.exam_slug)
                    ),
                    ResourceRecord.exam_codes.contains([filters.exam_slug]),
                )
            )
        if filters.subject_code is not None:
            stmt = stmt.where(ResourceRecord.subject_codes.contains([filters.subject_code]))
        if filters.query:
            pattern = like_pattern(filters.query)
            stmt = stmt.where(
                or_(
                    ResourceRecord.title.ilike(pattern, escape="\\"),
                    ResourceRecord.description.ilike(pattern, escape="\\"),
                )
            )
        if filters.organization is not None:
            stmt = stmt.where(
                ResourceRecord.source_id.in_(
                    select(Source.id).where(
                        Source.organization.ilike(like_pattern(filters.organization), escape="\\")
                    )
                )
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
        display: Collection[PermissionStatus] | None = None,
        offset: int,
        limit: int,
    ) -> tuple[Sequence[ResourceRecord], int]:
        base = self._filtered(filters, visible, display)
        total = self._session.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self._session.scalars(
            base.options(joinedload(ResourceRecord.source), joinedload(ResourceRecord.exam))
            .order_by(ResourceRecord.title, ResourceRecord.id)
            .offset(offset)
            .limit(limit)
        ).all()
        return rows, total

    def get(
        self,
        resource_id: uuid.UUID,
        *,
        visible: Collection[ReviewStatus],
        display: Collection[PermissionStatus] | None = None,
    ) -> ResourceRecord | None:
        conditions = [
            ResourceRecord.id == resource_id,
            ResourceRecord.verification_status.in_(list(visible)),
        ]
        if display is not None:
            conditions.append(ResourceRecord.public_display_status.in_(list(display)))
        stmt = (
            select(ResourceRecord)
            .where(*conditions)
            .options(
                joinedload(ResourceRecord.source),
                joinedload(ResourceRecord.exam),
                joinedload(ResourceRecord.exam_version),
                joinedload(ResourceRecord.subject),
                joinedload(ResourceRecord.license),
            )
        )
        return self._session.scalars(stmt).one_or_none()
