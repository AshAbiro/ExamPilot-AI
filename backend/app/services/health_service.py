"""Readiness checks: database connectivity and migration state."""

from __future__ import annotations

from functools import lru_cache

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import BACKEND_ROOT
from app.core.logging import get_logger
from app.schemas.system import CheckResult, ReadinessResponse

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def migration_head() -> str | None:
    """The newest Alembic revision shipped with this build."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_current_head()


def check_readiness(engine: Engine, expected_head: str | None) -> ReadinessResponse:
    checks: dict[str, CheckResult] = {}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            checks["database"] = CheckResult(status="ok")
            try:
                current = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one_or_none()
            except SQLAlchemyError:
                current = None
        if current is not None and current == expected_head:
            checks["migrations"] = CheckResult(status="ok", detail=f"revision {current}")
        else:
            checks["migrations"] = CheckResult(
                status="error",
                detail=f"database at {current or 'no revision'}, expected {expected_head}",
            )
    except SQLAlchemyError as exc:
        # Log the driver error server-side; clients only learn that it is unreachable.
        logger.warning("readiness_database_unreachable", error_type=type(exc).__name__)
        checks["database"] = CheckResult(status="error", detail="database unreachable")
        checks["migrations"] = CheckResult(status="error", detail="not checked")

    ready = all(check.status == "ok" for check in checks.values())
    return ReadinessResponse(status="ready" if ready else "not_ready", checks=checks)
