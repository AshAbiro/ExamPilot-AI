"""Version 1 of the public API."""

from __future__ import annotations

from fastapi import APIRouter

from app import __version__
from app.api.deps import SettingsDep
from app.api.v1 import account, attempts, exams, resources, sources, tutor, writing
from app.schemas.system import VersionResponse

api_router = APIRouter()


@api_router.get("/version", response_model=VersionResponse, tags=["operations"])
def version(settings: SettingsDep) -> VersionResponse:
    return VersionResponse(api_version="v1", app_version=__version__, git_sha=settings.git_sha)


api_router.include_router(account.router)
api_router.include_router(attempts.router)
api_router.include_router(exams.router)
api_router.include_router(resources.router)
api_router.include_router(sources.router)
api_router.include_router(tutor.router)
api_router.include_router(writing.router)
