"""Centralised, validated application configuration.

All settings come from environment variables prefixed with ``EXAMPILOT_`` (or a
local ``.env`` file at the repository root during development). Secrets are held
in :class:`pydantic.SecretStr` so they never appear in ``repr()`` or logs.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
ENV_FILE = REPO_ROOT / ".env"

# Placeholder or trivially guessable passwords that must never reach production.
_WEAK_PASSWORDS = frozenset({"", "postgres", "password", "admin", "root", "exampilot", "secret"})
_ALLOWED_DRIVERS = frozenset({"postgresql", "postgresql+psycopg"})


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


def parse_database_url(raw: str) -> URL:
    """Parse and validate a PostgreSQL URL, normalising the driver to psycopg 3."""
    try:
        url = make_url(raw)
    except ArgumentError as exc:
        raise ValueError("database URL is not a valid SQLAlchemy URL") from exc
    if url.drivername not in _ALLOWED_DRIVERS:
        raise ValueError("database URL must use the postgresql or postgresql+psycopg scheme")
    if not url.host or not url.database:
        raise ValueError("database URL must include a host and a database name")
    return url.set(drivername="postgresql+psycopg")


def _is_weak_password(password: str | None) -> bool:
    if password is None:
        return True
    lowered = password.lower()
    return lowered in _WEAK_PASSWORDS or "change_me" in lowered or "changeme" in lowered


class Settings(BaseSettings):
    """Runtime configuration for the API process."""

    model_config = SettingsConfigDict(
        env_prefix="EXAMPILOT_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Environment = Environment.DEVELOPMENT
    app_name: str = "ExamPilot AI API"
    git_sha: str | None = Field(default=None, max_length=64)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # None means "decide from the environment": JSON in production, console otherwise.
    log_json: bool | None = None

    database_url: SecretStr
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=5, ge=0, le=50)
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    database_statement_timeout_ms: int = Field(default=15_000, ge=100, le=300_000)

    cors_allow_origins: Annotated[list[str], NoDecode] = Field(default_factory=list[str])
    cors_allow_origin_regex: str | None = None

    # None means "decide from the environment": enabled outside production.
    docs_enabled: bool | None = None

    ai_provider: Literal["none", "mock"] = "none"
    ai_request_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    ai_max_retries: int = Field(default=2, ge=0, le=10)
    # AI tutor explanations per learner per UTC day (a cost control).
    tutor_daily_limit: int = Field(default=20, ge=1, le=1000)

    # ---- Phase 1.2: administration and discovery --------------------------------
    # Administrative endpoints are not mounted at all unless explicitly enabled.
    admin_api_enabled: bool = False
    # Accept administrative requests only from loopback clients (defence in depth;
    # disable only behind a trusted reverse proxy that authenticates operators).
    admin_api_local_only: bool = True
    # Scheduled discovery stays off until explicitly configured and started.
    scheduler_enabled: bool = False
    scheduler_max_concurrent_jobs: int = Field(default=1, ge=1, le=4)
    scheduler_poll_seconds: int = Field(default=60, ge=5, le=3600)
    scheduler_stale_after_minutes: int = Field(default=30, ge=5, le=1440)
    # Optional page describing the bot, added to its User-Agent.
    discovery_contact_url: str | None = Field(default=None, pattern=r"^https://", max_length=200)

    # ---- Phase 1.3 & 1.4: acquisition & preprocessing --------------------------
    storage_root: Path = REPO_ROOT / "data"
    acquisition_max_bytes: int = Field(default=25 * 1024 * 1024, ge=1024, le=500 * 1024 * 1024)
    acquisition_max_redirects: int = Field(default=3, ge=0, le=10)
    acquisition_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    acquisition_read_timeout_seconds: float = Field(default=20.0, gt=0, le=300)

    # ---- Phase 1.9: learner accounts ----------------------------------------------
    # HMAC key for access tokens. Required (>= 32 characters) in production; outside
    # production a random per-process key is used when unset, so tokens do not
    # survive a restart.
    auth_token_secret: SecretStr | None = None
    auth_access_token_minutes: int = Field(default=15, ge=1, le=120)
    auth_refresh_token_days: int = Field(default=30, ge=1, le=180)
    auth_max_failed_logins: int = Field(default=5, ge=3, le=20)
    auth_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    # Per-client-address limit on sign-in and registration attempts (per process).
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        url = parse_database_url(value.get_secret_value())
        return SecretStr(url.render_as_string(hide_password=False))

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> Self:
        if self.environment is not Environment.PRODUCTION:
            return self
        problems: list[str] = []
        if "*" in self.cors_allow_origins:
            problems.append("CORS wildcard origins are not allowed in production")
        if any(origin.startswith("http://") for origin in self.cors_allow_origins):
            problems.append("CORS origins must use https in production")
        if _is_weak_password(make_url(self.database_url.get_secret_value()).password):
            problems.append("the database password is missing or is a placeholder")
        if self.ai_provider == "mock":
            problems.append("the mock AI provider is for automated tests only")
        if self.log_level == "DEBUG":
            problems.append("DEBUG logging is not allowed in production")
        secret = self.auth_token_secret.get_secret_value() if self.auth_token_secret else ""
        if len(secret) < 32:
            problems.append("EXAMPILOT_AUTH_TOKEN_SECRET must be set to at least 32 characters")
        if self.admin_api_enabled and not self.admin_api_local_only:
            problems.append(
                "the admin API may only be enabled in production in local-only mode "
                "until production user authentication exists"
            )
        if problems:
            raise ValueError("unsafe production configuration: " + "; ".join(problems))
        return self

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def use_json_logs(self) -> bool:
        return self.is_production if self.log_json is None else self.log_json

    @property
    def api_docs_enabled(self) -> bool:
        return (not self.is_production) if self.docs_enabled is None else self.docs_enabled

    @property
    def database_url_obj(self) -> URL:
        return make_url(self.database_url.get_secret_value())


class MigrationSettings(BaseSettings):
    """Connection used by Alembic. Prefers the schema-owner role when configured."""

    model_config = SettingsConfigDict(
        env_prefix="EXAMPILOT_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    migration_database_url: SecretStr | None = None
    database_url: SecretStr | None = None

    def resolve_url(self) -> URL:
        chosen = self.migration_database_url or self.database_url
        if chosen is None:
            raise ValueError(
                "set EXAMPILOT_MIGRATION_DATABASE_URL (or EXAMPILOT_DATABASE_URL) to run migrations"
            )
        return parse_database_url(chosen.get_secret_value())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached). Raises if configuration is invalid."""
    return Settings()  # pyright: ignore[reportCallIssue]  # values come from the environment
