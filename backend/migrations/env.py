"""Alembic environment.

URL resolution order:
1. ``config.attributes["database_url"]`` (programmatic use, e.g. the test suite),
2. ``-x database_url=...`` on the command line,
3. ``EXAMPILOT_MIGRATION_DATABASE_URL`` then ``EXAMPILOT_DATABASE_URL``.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL

import app.models  # noqa: F401  (registers all tables on Base.metadata)
from app.core.config import MigrationSettings, parse_database_url
from app.db.base import Base

config = context.config
if config.config_file_name is not None and not config.attributes.get("skip_logging_config"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_url() -> URL:
    explicit = config.attributes.get("database_url")
    if explicit:
        return parse_database_url(str(explicit))
    x_args = context.get_x_argument(as_dictionary=True)
    if x_args.get("database_url"):
        return parse_database_url(x_args["database_url"])
    return MigrationSettings().resolve_url()


def run_migrations_offline() -> None:
    context.configure(
        url=_resolve_url().render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(_resolve_url(), poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
