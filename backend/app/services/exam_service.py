"""Examination registry use cases."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.exam import Exam
from app.repositories.exam_repository import ExamFilters, ExamRepository
from app.schemas.common import Page, PageParams
from app.schemas.exam import (
    ExamDetail,
    ExamSummary,
    ExamVersionOut,
    SourceReference,
    SubjectOut,
)


class ExamService:
    def __init__(self, session: Session) -> None:
        self._repo = ExamRepository(session)

    def list_exams(self, filters: ExamFilters, params: PageParams) -> Page[ExamSummary]:
        rows, total = self._repo.list(filters, offset=params.offset, limit=params.page_size)
        return Page[ExamSummary].build(
            [ExamSummary.model_validate(row) for row in rows], total, params
        )

    def get_exam(self, slug: str) -> ExamDetail:
        exam = self._repo.get_by_slug(slug)
        if exam is None:
            raise NotFoundError(f"Exam '{slug}' was not found.")
        return _to_detail(exam)


def _to_detail(exam: Exam) -> ExamDetail:
    versions = [ExamVersionOut.model_validate(v) for v in exam.versions]
    current = next((v for v in versions if v.is_current), None)
    summary = ExamSummary.model_validate(exam)
    return ExamDetail(
        **summary.model_dump(),
        description=exam.description,
        verification_notes=exam.verification_notes,
        source_references=[SourceReference.model_validate(r) for r in exam.source_references],
        subjects=[SubjectOut.model_validate(s) for s in exam.subjects],
        current_version=current,
        versions=versions,
    )
