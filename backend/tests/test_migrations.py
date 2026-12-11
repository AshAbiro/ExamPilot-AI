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
    "acquisition_jobs",
    "resource_artifacts",
    "processing_jobs",
    "processed_documents",
    "document_segments",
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


def test_0002_preserves_existing_rows(engine: Engine, alembic_config: Config) -> None:
    """Upgrading a Phase 1.1 database keeps every row and adds deny-by-default columns."""
    command.downgrade(alembic_config, "0001")
    try:
        with engine.begin() as connection:
            source_id = connection.execute(
                text(
                    "INSERT INTO sources (slug, name, organization, base_url, source_type,"
                    " record_origin, review_status) VALUES ('legacy-source', 'Legacy',"
                    " 'Legacy Org', 'https://legacy.example.org', 'other', 'imported',"
                    " 'approved') RETURNING id"
                )
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO resource_records (title, source_id, source_url,"
                    " resource_category, language, record_origin) VALUES ('Legacy page',"
                    " :sid, 'https://legacy.example.org/page', 'other', 'en', 'curated')"
                ),
                {"sid": source_id},
            )
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            source = connection.execute(
                text(
                    "SELECT name, review_status, category, crawl_policy, discovery_enabled,"
                    " metadata_collection_status FROM sources WHERE slug = 'legacy-source'"
                )
            ).one()
            assert tuple(source) == ("Legacy", "approved", "other", "none", False, "unknown")
            record = connection.execute(
                text(
                    "SELECT title, record_origin, public_display_status, download_status,"
                    " verification_status FROM resource_records"
                    " WHERE source_url = 'https://legacy.example.org/page'"
                )
            ).one()
            assert tuple(record) == ("Legacy page", "curated", "unknown", "unknown", "discovered")
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM resource_records"))
            connection.execute(text("DELETE FROM sources WHERE slug = 'legacy-source'"))
        command.upgrade(alembic_config, "head")
