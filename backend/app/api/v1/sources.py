"""/api/v1/sources and /api/v1/taxonomy: public, read-only directory metadata."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import PageParamsDep, SessionDep
from app.models.enums import SourceCategory
from app.models.exam import SLUG_PATTERN
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.source import SourceDetail, SourceSummary, TaxonomyResponse
from app.services.source_service import SourceService, taxonomy

router = APIRouter(tags=["sources"], responses=ERROR_RESPONSES)


@router.get("/sources", response_model=Page[SourceSummary], summary="List registered sources")
def list_sources(
    session: SessionDep,
    page_params: PageParamsDep,
    category: SourceCategory | None = None,
    exam: Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=80)] = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
) -> Page[SourceSummary]:
    return SourceService(session).list_public(
        page_params, category=category, exam=exam, query=q.strip() if q else None
    )


@router.get(
    "/sources/{slug}",
    response_model=SourceDetail,
    summary="Get one source",
    responses=NOT_FOUND_RESPONSE,
)
def get_source(
    session: SessionDep, slug: Annotated[str, Path(pattern=SLUG_PATTERN, max_length=80)]
) -> SourceDetail:
    return SourceService(session).get_public(slug)


@router.get("/taxonomy", response_model=TaxonomyResponse, summary="Exam and subject codes")
def get_taxonomy() -> TaxonomyResponse:
    return taxonomy()
