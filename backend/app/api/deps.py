"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session, sessionmaker

from ai_engine.config import AIEngineConfig, build_gateway
from ai_engine.gateway import AIGateway
from ai_engine.retry import RetryPolicy
from app.core.config import Settings
from app.schemas.common import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, PageParams


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_session(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session


def get_page_params(
    page: Annotated[int, Query(ge=1, le=10_000, description="1-based page number")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=f"Items per page (max {MAX_PAGE_SIZE})")
    ] = DEFAULT_PAGE_SIZE,
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
PageParamsDep = Annotated[PageParams, Depends(get_page_params)]


def get_gateway(settings: SettingsDep) -> AIGateway:
    """The configured AI gateway. With provider "none", every call reports "unavailable"."""
    return build_gateway(
        AIEngineConfig(
            provider=settings.ai_provider,
            timeout_seconds=settings.ai_request_timeout_seconds,
            retry=RetryPolicy(max_attempts=settings.ai_max_retries + 1),
            is_production=settings.is_production,
        )
    )


GatewayDep = Annotated[AIGateway, Depends(get_gateway)]
