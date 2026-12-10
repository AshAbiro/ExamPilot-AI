"""Operational CLI.

    python -m app.cli seed-dev [--link-report report.json]
    python -m app.cli import-sources [--file sources.yaml] [--link-report report.json]
    python -m app.cli check-db

Run from the repository root with ``backend`` on PYTHONPATH (the scripts do this).
Each command runs in a single transaction: either everything is written or nothing.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import redact_text
from app.db.session import create_db_engine, create_session_factory, ping
from app.services.registry_import import (
    ImportReport,
    SeedFileError,
    import_sources,
    seed_development_data,
)
from data_pipeline.source_registry.loader import DEFAULT_REGISTRY_PATH, RegistryValidationError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-dev", help="import licences, exam registry, sources, resources")
    seed.add_argument("--link-report", type=Path)
    sources = sub.add_parser("import-sources", help="import/refresh the source registry")
    sources.add_argument("--file", type=Path, default=DEFAULT_REGISTRY_PATH)
    sources.add_argument("--link-report", type=Path)
    sub.add_parser("check-db", help="verify database connectivity")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_db_engine(settings)
    try:
        if args.command == "check-db":
            ping(engine)
            url = settings.database_url_obj
            print(f"database OK ({url.host}/{url.database})")
            return 0
        factory = create_session_factory(engine)
        with factory.begin() as session:
            if args.command == "seed-dev":
                report = seed_development_data(session, link_report=args.link_report)
            else:
                report = ImportReport()
                import_sources(session, report, path=args.file, link_report=args.link_report)
    except (SeedFileError, RegistryValidationError) as exc:
        print(f"error: {exc}")
        return 1
    except SQLAlchemyError as exc:
        print(f"database error ({type(exc).__name__}): {redact_text(str(exc)).splitlines()[0]}")
        return 2
    finally:
        engine.dispose()
    print(f"import committed ({report.summary()}); legend: +created ~updated =unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
