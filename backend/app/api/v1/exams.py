"""/api/v1/exams — examination registry (read-only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import PageParamsDep, SessionDep
from app.models.enums import AvailabilityStatus, ExamCategory, MetadataVerificationStatus
from app.models.exam import SLUG_PATTERN
from app.repositories.exam_repository import ExamFilters
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.exam import ExamDetail, ExamSummary
from app.services.exam_service import ExamService

router = APIRouter(prefix="/exams", tags=["exams"], responses=ERROR_RESPONSES)

SlugPath = Annotated[str, Path(pattern=SLUG_PATTERN, max_length=80, description="Exam slug")]


@router.get("", response_model=Page[ExamSummary], summary="List examinations")
def list_exams(
    session: SessionDep,
    page_params: PageParamsDep,
    category: ExamCategory | None = None,
    family: Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=80)] = None,
    availability: AvailabilityStatus | None = None,
    verification_status: MetadataVerificationStatus | None = None,
    language: Annotated[
        str | None, Query(pattern=r"^[a-z]{2,3}$", description="ISO 639 code, e.g. en, bn")
    ] = None,
    q: Annotated[
        str | None, Query(min_length=1, max_length=100, description="Search name/provider")
    ] = None,
) -> Page[ExamSummary]:
    filters = ExamFilters(
        category=category,
        family=family,
        availability=availability,
        verification_status=verification_status,
        language=language,
        query=q.strip() if q else None,
    )
    return ExamService(session).list_exams(filters, page_params)


@router.get(
    "/{exam_slug}",
    response_model=ExamDetail,
    summary="Get one examination",
    responses=NOT_FOUND_RESPONSE,
)
def get_exam(exam_slug: SlugPath, session: SessionDep) -> ExamDetail:
    return ExamService(session).get_exam(exam_slug)
