"""Configuration validation and secret handling."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Environment, MigrationSettings, Settings, parse_database_url

STRONG_URL = "postgresql+psycopg://app:Str0ng-Random-Value@db.internal:5432/exampilot"


def build(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # pyright: ignore[reportCallIssue, reportArgumentType]


def _clear_database_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """CI exports real connection URLs; these tests need them absent."""
    for name in ("EXAMPILOT_DATABASE_URL", "EXAMPILOT_MIGRATION_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_database_env(monkeypatch)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize(
    "url",
    [
        "mysql://u:p@h/db",
        "sqlite:///file.db",
        "not a url",
        "postgresql://u:p@/db",  # no host
        "postgresql://u:p@host",  # no database
    ],
)
def test_rejects_invalid_database_urls(url: str) -> None:
    with pytest.raises(ValidationError):
        build(database_url=url)


def test_normalises_driver_to_psycopg() -> None:
    url = parse_database_url("postgresql://u:p@h:5432/db")
    assert url.drivername == "postgresql+psycopg"


def test_secret_never_appears_in_repr_or_dump() -> None:
    settings = build(database_url=STRONG_URL)
    assert "Str0ng-Random-Value" not in repr(settings)
    assert "Str0ng-Random-Value" not in str(settings.model_dump())
    assert "Str0ng-Random-Value" not in settings.model_dump_json()


def test_cors_origins_parsed_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAMPILOT_DATABASE_URL", STRONG_URL)
    monkeypatch.setenv("EXAMPILOT_CORS_ALLOW_ORIGINS", "https://a.example, https://b.example")
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.cors_allow_origins == ["https://a.example", "https://b.example"]


def test_development_defaults() -> None:
    settings = build(database_url=STRONG_URL)
    assert settings.environment is Environment.DEVELOPMENT
    assert settings.api_docs_enabled is True
    assert settings.use_json_logs is False
    assert settings.ai_provider == "none"


def test_production_defaults_are_locked_down() -> None:
    settings = build(database_url=STRONG_URL, environment="production", auth_token_secret="s" * 40)
    assert settings.api_docs_enabled is False
    assert settings.use_json_logs is True


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"cors_allow_origins": ["*"]}, "wildcard"),
        ({"cors_allow_origins": ["http://insecure.example"]}, "https"),
        ({"database_url": "postgresql://app:CHANGE_ME@db/exampilot"}, "placeholder"),
        ({"database_url": "postgresql://app:postgres@db/exampilot"}, "placeholder"),
        ({"database_url": "postgresql://app@db/exampilot"}, "placeholder"),
        ({"ai_provider": "mock"}, "mock"),
        ({"log_level": "DEBUG"}, "DEBUG"),
        ({"auth_token_secret": None}, "AUTH_TOKEN_SECRET"),
        ({"auth_token_secret": "short"}, "AUTH_TOKEN_SECRET"),
    ],
)
def test_unsafe_production_configuration_is_rejected(
    overrides: dict[str, object], fragment: str
) -> None:
    values: dict[str, object] = {
        "database_url": STRONG_URL,
        "environment": "production",
        "auth_token_secret": "s" * 40,  # valid, so each case fails for one reason only
    }
    values.update(overrides)
    with pytest.raises(ValidationError) as excinfo:
        build(**values)
    assert fragment in str(excinfo.value)
    # The rejected password must not leak through the error message either.
    assert "Str0ng-Random-Value" not in str(excinfo.value)


def test_migration_settings_prefer_owner_url() -> None:
    settings = MigrationSettings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        migration_database_url="postgresql://owner:x@h/db",  # pyright: ignore[reportArgumentType]
        database_url="postgresql://app:y@h/db",  # pyright: ignore[reportArgumentType]
    )
    assert settings.resolve_url().username == "owner"


def test_migration_settings_require_a_url(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_database_env(monkeypatch)
    with pytest.raises(ValueError, match="EXAMPILOT_MIGRATION_DATABASE_URL"):
        MigrationSettings(_env_file=None).resolve_url()  # pyright: ignore[reportCallIssue]
