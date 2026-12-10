"""Migration behaviour: reversible, and in sync with the models."""

from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

import app.models  # noqa: F401
from app.db.base import Base
from app.services.health_service import migration_head

EXPECTED_TABLES = {
    "exams",
    "exam_versions",
    "exam_sections",
    "exam_subjects",
    "subjects",
    "topics",
    "sources",
    "resource_licenses",
    "resource_records",
    "resource_acquisitions",
    "verification_records",
}


def test_single_linear_head(alembic_config: Config) -> None:
    script = ScriptDirectory.from_config(alembic_config)
    assert len(script.get_heads()) == 1
    assert script.get_current_head() == migration_head()


def test_schema_has_all_tables(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())
    assert tables >= EXPECTED_TABLES
    assert "alembic_version" in tables


def test_models_and_migrations_are_in_sync(engine: Engine) -> None:
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []


def test_downgrade_and_upgrade_round_trip(engine: Engine, alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    remaining = set(inspect(engine).get_table_names()) & EXPECTED_TABLES
    assert remaining == set()
    command.upgrade(alembic_config, "head")
    assert set(inspect(engine).get_table_names()) >= EXPECTED_TABLES
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == migration_head()
