"""Shared fixtures.

Database tests run against EXAMPILOT_TEST_DATABASE_URL, whose database name MUST
end in ``_test`` (enforced: the suite aborts otherwise). The schema is rebuilt
once per session via Alembic (downgrade base -> upgrade head), and every test runs
inside a transaction that is rolled back afterwards.

If the test database is unreachable, DB tests are skipped — unless
EXAMPILOT_REQUIRE_DB_TESTS=1 (set in CI), in which case they fail.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.core.config import BACKEND_ROOT, ENV_FILE, Settings
from app.main import create_app
from app.services.registry_import import seed_development_data


class _TestEnv(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EXAMPILOT_", env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )
    test_database_url: SecretStr | None = None
    require_db_tests: bool = False


_ENV = _TestEnv()


def _test_db_url() -> str | None:
    if _ENV.test_database_url is None:
        return None
    url = make_url(_ENV.test_database_url.get_secret_value()).set(drivername="postgresql+psycopg")
    if not (url.database or "").endswith("_test"):
        pytest.exit(
            f"Refusing to run: test database name {url.database!r} must end with '_test'.",
            returncode=2,
        )
    return url.render_as_string(hide_password=False)


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "database_url": _test_db_url() or "postgresql+psycopg://user:pw@127.0.0.1:1/unused_test",
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # pyright: ignore[reportCallIssue]


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = _test_db_url()
    if url is None:
        message = "EXAMPILOT_TEST_DATABASE_URL is not set"
        if _ENV.require_db_tests:
            pytest.fail(message)
        pytest.skip(message)
    return url


@pytest.fixture(scope="session")
def alembic_config(test_db_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = test_db_url
    config.attributes["skip_logging_config"] = True
    return config


@pytest.fixture(scope="session")
def engine(test_db_url: str, alembic_config: Config) -> Iterator[Engine]:
    eng = create_engine(test_db_url, pool_pre_ping=True)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as exc:
        eng.dispose()
        message = f"test database unreachable ({type(exc).__name__})"
        if _ENV.require_db_tests:
            pytest.fail(message)
        pytest.skip(message)
    # Fresh schema for the run; also exercises the full downgrade path.
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def seeded_session(db_session: Session) -> Session:
    seed_development_data(db_session)
    return db_session


def _client_for(session: Session, **setting_overrides: Any) -> Iterator[TestClient]:
    app = create_app(make_settings(**setting_overrides))

    def _override() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = _override
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def client(seeded_session: Session) -> Iterator[TestClient]:
    """API client whose requests see the seeded, rolled-back test transaction."""
    yield from _client_for(seeded_session)


@pytest.fixture
def empty_client(db_session: Session) -> Iterator[TestClient]:
    """API client over an empty (migrated, unseeded) database."""
    yield from _client_for(db_session)


@pytest.fixture
def offline_client() -> Iterator[TestClient]:
    """API client whose database is unreachable (closed port). No DB needed."""
    app = create_app(
        make_settings(
            database_url="postgresql+psycopg://nobody:secret-pw@127.0.0.1:1/offline_test",
            database_connect_timeout_seconds=1,
        )
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    db_fixtures = {"engine", "db_session", "seeded_session", "client", "empty_client"}
    for item in items:
        if db_fixtures & set(getattr(item, "fixturenames", ())):
            item.add_marker(pytest.mark.db)
