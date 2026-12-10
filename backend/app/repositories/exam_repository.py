"""Data access for the examination registry. All queries are parameterised."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import (
    AvailabilityStatus,
    ExamCategory,
    MetadataVerificationStatus,
)
from app.models.exam import Exam, ExamVersion


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True, slots=True)
class ExamFilters:
    category: ExamCategory | None = None
    family: str | None = None
    availability: AvailabilityStatus | None = None
    verification_status: MetadataVerificationStatus | None = None
    language: str | None = None
    query: str | None = None


class ExamRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _filtered(self, filters: ExamFilters) -> Select[Exam]:
        stmt = select(Exam)
        if filters.category is not None:
            stmt = stmt.where(Exam.category == filters.category)
        if filters.family is not None:
            stmt = stmt.where(Exam.family == filters.family)
        if filters.availability is not None:
            stmt = stmt.where(Exam.availability_status == filters.availability)
        if filters.verification_status is not None:
            stmt = stmt.where(Exam.verification_status == filters.verification_status)
        if filters.language is not None:
            stmt = stmt.where(Exam.supported_languages.contains([filters.language]))
        if filters.query:
            pattern = f"%{escape_like(filters.query)}%"
            stmt = stmt.where(
                or_(
                    Exam.name.ilike(pattern, escape="\\"),
                    Exam.short_name.ilike(pattern, escape="\\"),
                    Exam.provider_name.ilike(pattern, escape="\\"),
                )
            )
        return stmt

    def list(self, filters: ExamFilters, *, offset: int, limit: int) -> tuple[Sequence[Exam], int]:
        base = self._filtered(filters)
        total = self._session.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self._session.scalars(
            base.order_by(Exam.name, Exam.slug).offset(offset).limit(limit)
        ).all()
        return rows, total

    def get_by_slug(self, slug: str) -> Exam | None:
        stmt = (
            select(Exam)
            .where(Exam.slug == slug)
            .options(
                selectinload(Exam.versions).selectinload(ExamVersion.sections),
                selectinload(Exam.subjects),
            )
        )
        return self._session.scalars(stmt).one_or_none()
