"""Application factory.

Run locally with:  uvicorn app.main:create_app --factory --app-dir backend
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.core.request_context import REQUEST_ID_HEADER
from app.db.session import create_db_engine, create_session_factory
from app.services.health_service import migration_head

logger = get_logger(__name__)

DESCRIPTION = """
ExamPilot AI backend (Phase 1.1 foundation).

* Read-only examination registry and resource-registry metadata.
* Records marked `record_origin = development_seed` are development metadata, not production
  content.
* ExamPilot AI is an independent preparation tool. It is not affiliated with, endorsed by or
  an official product of any examination body.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.use_json_logs)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # Engine creation is lazy (no connection yet), so the API starts even if the
        # database is down; /ready reports the real state.
        engine = create_db_engine(settings)
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.migration_head = migration_head()
        logger.info(
            "startup",
            environment=settings.environment.value,
            version=__version__,
            database_host=settings.database_url_obj.host,
        )
        try:
            yield
        finally:
            engine.dispose()
            logger.info("shutdown")

    docs = settings.api_docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings

    register_exception_handlers(app)

    # Middleware: the last added is the outermost.
    if settings.cors_allow_origins or settings.cors_allow_origin_regex:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_origin_regex=settings.cors_allow_origin_regex,
            allow_credentials=False,
            allow_methods=["GET", "OPTIONS"],
            allow_headers=["Accept", "Accept-Language", "Content-Type", REQUEST_ID_HEADER],
            expose_headers=[REQUEST_ID_HEADER],
            max_age=600,
        )
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=settings.is_production)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")
    if settings.admin_api_enabled:
        # Not mounted at all unless explicitly enabled: no anonymous surface exists.
        from app.api.admin.router import router as admin_router  # noqa: PLC0415

        app.include_router(admin_router, prefix="/api/v1")
    return app
