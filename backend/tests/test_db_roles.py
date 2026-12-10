"""Least privilege: the runtime role can read and write data but cannot change the schema.

Uses the app role's password from EXAMPILOT_DB_APP_PASSWORD (set by
scripts/bootstrap_env.py locally and by the CI workflow) against the *_test
database. Skipped only when that password is not configured, unless
EXAMPILOT_REQUIRE_DB_TESTS=1.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError

from app.core.config import ENV_FILE

APP_ROLE = "exampilot_app"


class _RoleEnv(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EXAMPILOT_", env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )
    db_app_password: SecretStr | None = None
    require_db_tests: bool = False


@pytest.fixture
def app_connection(engine: Engine, test_db_url: str) -> Iterator[Connection]:
    # `engine` guarantees the schema exists (migrated by the owner role).
    del engine
    env = _RoleEnv()
    password = env.db_app_password.get_secret_value() if env.db_app_password else ""
    if not password or password.startswith("__"):
        message = "EXAMPILOT_DB_APP_PASSWORD is not configured"
        if env.require_db_tests:
            pytest.fail(message)
        pytest.skip(message)
    url = make_url(test_db_url).set(username=APP_ROLE, password=password)
    app_engine = create_engine(url, pool_pre_ping=True)
    try:
        with app_engine.connect() as connection:
            yield connection
            connection.rollback()
    finally:
        app_engine.dispose()


@pytest.mark.db
def test_app_role_can_read_registry_tables(app_connection: Connection) -> None:
    assert app_connection.execute(text("SELECT current_user")).scalar_one() == APP_ROLE
    count = app_connection.execute(text("SELECT count(*) FROM exams")).scalar_one()
    assert count >= 0


@pytest.mark.db
@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.should_not_exist (id integer)",
        "ALTER TABLE exams ADD COLUMN should_not_exist integer",
        "DROP TABLE exams",
        "TRUNCATE alembic_version",
    ],
)
def test_app_role_cannot_change_schema(app_connection: Connection, statement: str) -> None:
    with pytest.raises(ProgrammingError) as excinfo:
        app_connection.execute(text(statement))
    assert "permission denied" in str(excinfo.value.orig).lower() or "must be owner" in str(
        excinfo.value.orig
    )
    app_connection.rollback()
