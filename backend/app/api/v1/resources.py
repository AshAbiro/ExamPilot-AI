"""/api/v1/resources: public resource-registry metadata (read-only).

Only resources a reviewer has approved (which requires verified rights) and
whose public display is permitted are visible. Everything else, including
freshly discovered records, returns 404 and never appears in listings.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import PageParamsDep, SessionDep
from app.models.enums import ContentLanguage, LicenseStatus, ResourceCategory, ReviewStatus
from app.models.exam import SLUG_PATTERN
from app.repositories.resource_repository import ResourceFilters
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.resource import ResourceDetail, ResourceSummary
from app.services.resource_service import ResourceService

router = APIRouter(prefix="/resources", tags=["resources"], responses=ERROR_RESPONSES)

SlugQuery = Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=80)]


@router.get("", response_model=Page[ResourceSummary], summary="List resource metadata")
def list_resources(
    session: SessionDep,
    page_params: PageParamsDep,
    exam: SlugQuery = None,
    source: SlugQuery = None,
    language: ContentLanguage | None = None,
    category: ResourceCategory | None = None,
    verification_status: ReviewStatus | None = None,
    license_status: LicenseStatus | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100, description="Search text")] = None,
    subject: SlugQuery = None,
    organization: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
) -> Page[ResourceSummary]:
    filters = ResourceFilters(
        query=q.strip() if q else None,
        subject_code=subject,
        organization=organization.strip() if organization else None,
        exam_slug=exam,
        source_slug=source,
        language=language,
        category=category,
        verification_status=verification_status,
        license_status=license_status,
    )
    return ResourceService(session).list_public(filters, page_params)


@router.get(
    "/{resource_id}",
    response_model=ResourceDetail,
    summary="Get one resource's metadata",
    responses=NOT_FOUND_RESPONSE,
)
def get_resource(resource_id: uuid.UUID, session: SessionDep) -> ResourceDetail:
    return ResourceService(session).get_public(resource_id)
