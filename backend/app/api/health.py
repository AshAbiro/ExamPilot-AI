"""Unversioned operational endpoints: service root, liveness and readiness."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.api.deps import SettingsDep
from app.schemas.system import HealthResponse, ReadinessResponse, RootResponse
from app.services.health_service import check_readiness

router = APIRouter(tags=["operations"])


@router.get("/", response_model=RootResponse, summary="Service information")
def root(settings: SettingsDep) -> RootResponse:
    return RootResponse(
        name=settings.app_name,
        version=__version__,
        api="/api/v1",
        docs="/docs" if settings.api_docs_enabled else None,
    )


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health() -> HealthResponse:
    """Process is up. Does not touch the database (use /ready for that)."""
    return HealthResponse(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
)
def ready(request: Request) -> JSONResponse:
    """Database reachable and schema migrated to the revision this build expects."""
    result = check_readiness(request.app.state.engine, request.app.state.migration_head)
    return JSONResponse(
        status_code=200 if result.status == "ready" else 503,
        content=result.model_dump(mode="json"),
    )
