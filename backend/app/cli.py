"""Operational CLI.

Phase 1.1 commands (unchanged)::

    python -m app.cli seed-dev [--link-report report.json]
    python -m app.cli import-sources [--file sources.yaml] [--link-report report.json]
    python -m app.cli check-db

Phase 1.2 command groups (``python -m app.cli <group> --help`` for details)::

    sources    list | show | validate | quality | enable | disable | suspend | resume
    discover   SLUG [--dry-run] [--max-pages N]         run one bounded discovery now
    jobs       list | enqueue | cancel | retry | work   PostgreSQL-backed job queue
    runs       list | show
    resources  stats | list | export | register | import-file | review | quarantine
    changes    list | review
    evidence   add | verify
    rights     set | expire
    scheduler  run-once | run                          refused unless enabled in settings
    admin-token create | list | revoke

Every command that changes data requires ``--actor`` (who is doing it); the
audit trail records it as ``cli:<actor>``. Run from the repository root with
``backend`` on PYTHONPATH (the scripts do this). Output is JSON lines for
listings so it can be piped into other tools.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any, cast

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import redact_text
from app.db.session import create_db_engine, create_session_factory, ping
from app.models.discovery import AdminApiToken
from app.models.enums import (
    AdminRole,
    ChangeStatus,
    EvidenceType,
    JobStatus,
    PermissionKind,
    PermissionStatus,
    ReviewStatus,
    RunStatus,
    SourceCategory,
)
from app.schemas.admin import JobOut
from app.schemas.common import MAX_PAGE_SIZE, PageParams
from app.services import (
    acquisition_service,
    admin_auth,
    admin_service,
    export_service,
    processing_service,
    rights_service,
    scheduler,
)
from app.services.discovery_service import DiscoveryService, RunOutcome, engine_factory_for
from app.services.registry_import import (
    ImportReport,
    SeedFileError,
    import_sources,
    seed_development_data,
)
from app.services.resource_policy import apply_review_decision
from data_pipeline.acquisition.storage import ArtifactStorage
from data_pipeline.discovery.imports import ImportFileError, ImportRow
from data_pipeline.export import write_csv, write_json
from data_pipeline.source_registry.loader import (
    DEFAULT_REGISTRY_PATH,
    RegistryValidationError,
    load_registry,
)

Handler = Callable[[argparse.Namespace, sessionmaker[Session], Settings], int]


class CliError(Exception):
    """A user-facing error with a non-zero exit status."""


# ---------------------------------------------------------------------------- output
def _emit(value: BaseModel | dict[str, Any]) -> None:
    data = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    print(json.dumps(data, ensure_ascii=False, default=str))


def _emit_page(items: Sequence[BaseModel], total: int, page: int) -> None:
    for item in items:
        _emit(item)
    print(f"# page {page}, {len(items)} shown, {total} total", file=sys.stderr)


def _actor(args: argparse.Namespace) -> str:
    actor = (args.actor or "").strip()
    if not actor:
        raise CliError("--actor is required for commands that change data")
    return f"cli:{actor}"[:120]


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a UUID: {value}") from exc


def _when(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an ISO-8601 date/time: {value}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _params(args: argparse.Namespace) -> PageParams:
    return PageParams(page=args.page, page_size=args.page_size)


def _outcome(outcome: RunOutcome) -> dict[str, Any]:
    stats = outcome.stats
    report = outcome.report
    return {
        "run_id": str(outcome.run_id),
        "status": outcome.status.value,
        "dry_run_would_create": stats.would_create,
        "created": stats.created,
        "updated": stats.updated,
        "unchanged": stats.unchanged,
        "cross_source_duplicates": stats.duplicates,
        "changes_detected": stats.changes,
        "marked_missing": stats.missing,
        "items_found": len(report.items),
        "requests_made": report.requests_made,
        "pages_fetched": report.pages_fetched,
        "complete": report.complete and not report.partial_listing,
        "robots": report.robots_summary,
        "methods": [
            {
                "method": m.method,
                "items": m.items,
                "complete": m.complete,
                "error_code": m.error_code,
            }
            for m in report.methods
        ],
        "row_problems": [{"row": p.row, "message": p.message} for p in outcome.problems],
    }


def _service(factory: sessionmaker[Session], settings: Settings) -> DiscoveryService:
    return DiscoveryService(factory, engine_factory=engine_factory_for(settings))


# ---------------------------------------------------------------------------- sources
def _sources_list(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        page = admin_service.list_sources(
            session,
            _params(args),
            category=args.category,
            discovery_enabled=args.enabled,
            configured=args.configured,
            query=args.q,
        )
    _emit_page(page.items, page.total, page.page)
    return 0


def _sources_show(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        _emit(admin_service.source_detail(session, args.slug))
    return 0


def _sources_quality(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        _emit(admin_service.source_quality(session, args.slug))
    return 0


def _sources_validate(args: argparse.Namespace, _f: sessionmaker[Session], _s: Settings) -> int:
    registry = load_registry(args.file)
    configured = sum(1 for s in registry.sources if s.discovery is not None)
    print(f"registry OK: {len(registry.sources)} sources, {configured} with discovery config")
    return 0


def _source_action(action: str) -> Handler:
    def run(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
        actor = _actor(args)
        with factory() as session:
            source = admin_service.get_source(session, args.slug)
            if action == "enable":
                rights_service.enable_discovery(session, source, actor=actor)
            elif action == "disable":
                rights_service.disable_discovery(session, source, actor=actor)
            elif action == "suspend":
                rights_service.suspend_source(session, source, actor=actor, reason=args.reason)
            else:
                rights_service.resume_source(session, source, actor=actor)
            session.commit()
            _emit(admin_service.source_detail(session, args.slug))
        return 0

    return run


# ---------------------------------------------------------------------------- discovery
def _discover(args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings) -> int:
    outcome = _service(factory, settings).run_source(
        args.slug, initiated_by=_actor(args), dry_run=args.dry_run, max_pages=args.max_pages
    )
    _emit(_outcome(outcome))
    return 0 if outcome.status in (RunStatus.SUCCEEDED, RunStatus.PARTIALLY_SUCCEEDED) else 3


# ---------------------------------------------------------------------------- jobs / runs
def _jobs_list(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        page = admin_service.list_jobs(
            session, _params(args), status=args.status, source=args.source
        )
    _emit_page(page.items, page.total, page.page)
    return 0


def _jobs_enqueue(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        source = admin_service.get_source(session, args.slug)
        job = scheduler.enqueue(
            session, source, requested_by=actor, dry_run=args.dry_run, max_pages=args.max_pages
        )
        session.commit()
        _emit(JobOut.model_validate(job))
    return 0


def _jobs_cancel(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    _actor(args)
    with factory() as session:
        job = scheduler.cancel(session, args.job_id, datetime.now(UTC))
        session.commit()
        _emit(JobOut.model_validate(job))
    return 0


def _jobs_retry(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        job = scheduler.retry(session, args.job_id, requested_by=actor)
        session.commit()
        _emit(JobOut.model_validate(job))
    return 0


def _jobs_work(args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings) -> int:
    """Run queued jobs now, in this process, then exit. Not a daemon."""
    executed = scheduler.drain(
        factory,
        service=_service(factory, settings),
        worker_id=f"cli:{uuid.uuid4().hex[:8]}",
        max_running=settings.scheduler_max_concurrent_jobs,
        limit=args.limit,
    )
    print(f"executed {executed} job(s)")
    return 0


def _runs_list(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        page = admin_service.list_runs(
            session, _params(args), status=args.status, source=args.source
        )
    _emit_page(page.items, page.total, page.page)
    return 0


def _runs_show(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        _emit(admin_service.run_detail(session, args.run_id))
    return 0


# ---------------------------------------------------------------------------- resources
def _resources_stats(_a: argparse.Namespace, factory: sessionmaker[Session], _s: Settings) -> int:
    with factory() as session:
        _emit(admin_service.stats(session))
    return 0


def _resources_list(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        page = admin_service.list_resources(
            session,
            _params(args),
            status=args.status,
            source=args.source,
            duplicates_only=args.duplicates_only,
            missing_only=args.missing_only,
            query=args.q,
        )
    _emit_page(page.items, page.total, page.page)
    return 0


def _resources_export(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    out: Path = args.output
    if out.exists() and not args.overwrite:
        raise CliError(f"{out} exists; pass --overwrite to replace it")
    with factory() as session:
        rows = export_service.resource_rows(session, scope=args.scope, source_slug=args.source)
        # utf-8-sig: spreadsheet programs need the BOM to show Bangla correctly.
        encoding = "utf-8-sig" if args.format == "csv" else "utf-8"
        with out.open("w", encoding=encoding, newline="") as stream:
            count = (write_csv if args.format == "csv" else write_json)(rows, stream)
    print(f"exported {count} resource(s), scope={args.scope}, to {out}")
    return 0


def _resources_register(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    row = ImportRow.model_validate(
        {
            "url": args.url,
            "title": args.title,
            "description": args.description,
            "resource_type": args.resource_type,
            "language": args.language,
            "exam_codes": args.exam_codes or [],
            "declared_license": args.declared_license,
        }
    )
    try:
        outcome = _service(factory, settings).register(
            args.slug, row, initiated_by=_actor(args), dry_run=args.dry_run
        )
    except ValueError as exc:  # URL outside the source's domains, or not normalisable
        raise CliError(str(exc)) from exc
    _emit(_outcome(outcome))
    return 0


def _resources_import(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    path: Path = args.file
    fmt = args.format or ("json" if path.suffix.lower() == ".json" else "csv")
    outcome = _service(factory, settings).import_file(
        args.slug, path.read_bytes(), fmt, initiated_by=_actor(args), dry_run=args.dry_run
    )
    _emit(_outcome(outcome))
    return 0 if not outcome.problems else 4


def _resources_review(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        record = admin_service.get_resource(session, args.resource_id)
        apply_review_decision(
            session,
            record,
            new_status=args.status,
            reviewer_id=actor,
            notes=args.notes,
            evidence_url=args.evidence_url,
        )
        session.commit()
        _emit(admin_service.resource_detail(session, args.resource_id))
    return 0


def _resources_quarantine(
    args: argparse.Namespace, factory: sessionmaker[Session], _: Settings
) -> int:
    actor = _actor(args)
    with factory() as session:
        record = admin_service.get_resource(session, args.resource_id)
        rights_service.quarantine_resource(session, record, actor=actor, reason=args.reason)
        session.commit()
        _emit(admin_service.resource_detail(session, args.resource_id))
    return 0


# ---------------------------------------------------------------------------- changes
def _changes_list(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    with factory() as session:
        page = admin_service.list_changes(
            session,
            _params(args),
            status=args.status,
            requires_verification=True if args.needs_verification else None,
            source=args.source,
        )
    _emit_page(page.items, page.total, page.page)
    return 0


def _changes_review(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        change = admin_service.review_change(
            session, args.change_id, status=args.status, actor=actor, notes=args.notes
        )
        session.commit()
        print(json.dumps({"id": str(change.id), "status": change.status.value}))
    return 0


# ---------------------------------------------------------------------------- rights
def _subject(session: Session, args: argparse.Namespace) -> Any:
    if bool(args.source) == bool(args.resource):
        raise CliError("give exactly one of --source or --resource")
    if args.source:
        return admin_service.get_source(session, args.source)
    return admin_service.get_resource(session, args.resource)


def _evidence_add(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        evidence = rights_service.record_evidence(
            session,
            _subject(session, args),
            evidence_type=args.type,
            summary=args.summary,
            recorded_by=actor,
            url=args.url,
            license_identifier=args.license,
            expires_at=args.expires_at,
        )
        session.commit()
        print(json.dumps({"evidence_id": str(evidence.id), "verified": False}))
    return 0


def _evidence_verify(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        evidence = rights_service.verify_evidence(session, args.evidence_id, verified_by=actor)
        session.commit()
        print(json.dumps({"evidence_id": str(evidence.id), "verified_by": evidence.verified_by}))
    return 0


def _rights_set(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        change = rights_service.set_permission(
            session,
            _subject(session, args),
            permission=args.permission,
            new_status=args.status,
            changed_by=actor,
            reason=args.reason,
            evidence_id=args.evidence_id,
            expires_at=args.expires_at,
        )
        session.commit()
        print(
            json.dumps(
                {
                    "permission": change.permission.value,
                    "old": change.previous_status.value,
                    "new": change.new_status.value,
                }
            )
        )
    return 0


def _rights_expire(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    _actor(args)
    with factory() as session:
        count = rights_service.expire_permissions(session)
        session.commit()
    print(f"expired {count} permission grant(s)")
    return 0


# ---------------------------------------------------------------------------- scheduler
def _scheduler(args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings) -> int:
    sched = scheduler.Scheduler(settings, factory, _service(factory, settings))
    if args.scheduler_command == "run-once":
        _emit(sched.run_once())
        return 0

    # Foreground loop: stops on Ctrl+C / SIGTERM. Never installs itself as a service.
    def stop(_signum: int, _frame: FrameType | None) -> None:
        sched.stop_event.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    sched.run_forever()
    return 0


# ---------------------------------------------------------------------------- tokens
def _token_create(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    actor = _actor(args)
    with factory() as session:
        _token, secret = admin_auth.create_token(
            session, name=args.name, role=args.role, created_by=actor, expires_at=args.expires_at
        )
        session.commit()
    print(f"token for '{args.name}' ({args.role.value}); shown once, store it securely:")
    print(secret)
    return 0


def _token_list(_a: argparse.Namespace, factory: sessionmaker[Session], _s: Settings) -> int:
    with factory() as session:
        for token in session.scalars(select(AdminApiToken).order_by(AdminApiToken.name)):
            _emit(
                {
                    "name": token.name,
                    "role": token.role.value,
                    "created_by": token.created_by,
                    "created_at": token.created_at,
                    "expires_at": token.expires_at,
                    "revoked_at": token.revoked_at,
                    "last_used_at": token.last_used_at,
                }
            )
    return 0


def _token_revoke(args: argparse.Namespace, factory: sessionmaker[Session], _: Settings) -> int:
    _actor(args)
    with factory() as session:
        admin_auth.revoke_token(session, args.name)
        session.commit()
    print(f"revoked '{args.name}'")
    return 0


# ---------------------------------------------------------------------------- parser
def _paging(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument(
        "--page-size", type=int, default=50, choices=range(1, MAX_PAGE_SIZE + 1), metavar="N"
    )


def _mutating(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _tristate(value: str) -> bool:
    if value not in ("yes", "no"):
        raise argparse.ArgumentTypeError("use yes or no")
    return value == "yes"


def _add_sources(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    group = sub.add_parser("sources", help="inspect and manage registered sources")
    cmds = group.add_subparsers(dest="sources_command", required=True)
    p = cmds.add_parser("list")
    p.add_argument("--category", type=SourceCategory)
    p.add_argument("--enabled", type=_tristate, metavar="yes|no")
    p.add_argument("--configured", type=_tristate, metavar="yes|no")
    p.add_argument("--q")
    _paging(p)
    p.set_defaults(handler=_sources_list)
    for name, handler in (("show", _sources_show), ("quality", _sources_quality)):
        p = cmds.add_parser(name)
        p.add_argument("slug")
        p.set_defaults(handler=handler)
    p = cmds.add_parser("validate", help="validate sources.yaml (no database needed)")
    p.add_argument("--file", type=Path, default=DEFAULT_REGISTRY_PATH)
    p.set_defaults(handler=_sources_validate, needs_db=False)
    for name in ("enable", "disable", "suspend", "resume"):
        p = cmds.add_parser(name, help=f"{name} discovery for a source")
        p.add_argument("slug")
        _mutating(p)
        if name == "suspend":
            p.add_argument("--reason", required=True)
        p.set_defaults(handler=_source_action(name))


def _add_jobs_and_runs(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    p = sub.add_parser("discover", help="run one bounded discovery now (foreground)")
    p.add_argument("slug")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-pages", type=int, choices=range(1, 1001), metavar="N")
    _mutating(p)
    p.set_defaults(handler=_discover)

    group = sub.add_parser("jobs", help="discovery job queue")
    cmds = group.add_subparsers(dest="jobs_command", required=True)
    p = cmds.add_parser("list")
    p.add_argument("--status", type=JobStatus)
    p.add_argument("--source")
    _paging(p)
    p.set_defaults(handler=_jobs_list)
    p = cmds.add_parser("enqueue")
    p.add_argument("slug")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-pages", type=int, default=50, choices=range(1, 1001), metavar="N")
    _mutating(p)
    p.set_defaults(handler=_jobs_enqueue)
    for name, handler in (("cancel", _jobs_cancel), ("retry", _jobs_retry)):
        p = cmds.add_parser(name)
        p.add_argument("job_id", type=_uuid)
        _mutating(p)
        p.set_defaults(handler=handler)
    p = cmds.add_parser("work", help="run queued jobs in this process, then exit")
    p.add_argument("--limit", type=int, default=10, choices=range(1, 101), metavar="N")
    p.set_defaults(handler=_jobs_work)

    group = sub.add_parser("runs", help="discovery run history")
    cmds = group.add_subparsers(dest="runs_command", required=True)
    p = cmds.add_parser("list")
    p.add_argument("--status", type=RunStatus)
    p.add_argument("--source")
    _paging(p)
    p.set_defaults(handler=_runs_list)
    p = cmds.add_parser("show")
    p.add_argument("run_id", type=_uuid)
    p.set_defaults(handler=_runs_show)


def _add_resources(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    group = sub.add_parser("resources", help="resource records")
    cmds = group.add_subparsers(dest="resources_command", required=True)
    p = cmds.add_parser("stats", help="counts straight from the database")
    p.set_defaults(handler=_resources_stats)
    p = cmds.add_parser("list")
    p.add_argument("--status", type=ReviewStatus)
    p.add_argument("--source")
    p.add_argument("--duplicates-only", action="store_true")
    p.add_argument("--missing-only", action="store_true")
    p.add_argument("--q")
    _paging(p)
    p.set_defaults(handler=_resources_list)
    p = cmds.add_parser("export", help="CSV/JSON export of resource metadata")
    p.add_argument("--format", choices=("csv", "json"), default="csv")
    p.add_argument("--scope", choices=("public", "inventory"), default="public")
    p.add_argument("--source")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(handler=_resources_export)
    p = cmds.add_parser("register", help="register one resource by hand (metadata only)")
    p.add_argument("slug", help="source slug")
    p.add_argument("--url", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--description")
    p.add_argument("--resource-type")
    p.add_argument("--language", choices=("en", "bn", "mixed", "other", "unknown"))
    p.add_argument("--exam-code", dest="exam_codes", action="append")
    p.add_argument("--declared-license")
    p.add_argument("--dry-run", action="store_true")
    _mutating(p)
    p.set_defaults(handler=_resources_register)
    p = cmds.add_parser("import-file", help="import resource metadata from CSV or JSON")
    p.add_argument("slug", help="source slug")
    p.add_argument("file", type=Path)
    p.add_argument("--format", choices=("csv", "json"))
    p.add_argument("--dry-run", action="store_true")
    _mutating(p)
    p.set_defaults(handler=_resources_import)
    p = cmds.add_parser("review", help="move a resource through the review workflow")
    p.add_argument("resource_id", type=_uuid)
    p.add_argument("--status", type=ReviewStatus, required=True)
    p.add_argument("--notes", required=True)
    p.add_argument("--evidence-url")
    _mutating(p)
    p.set_defaults(handler=_resources_review)
    p = cmds.add_parser("quarantine", help="restrict a resource and hide it from students")
    p.add_argument("resource_id", type=_uuid)
    p.add_argument("--reason", required=True)
    _mutating(p)
    p.set_defaults(handler=_resources_quarantine)


def _add_changes(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    group = sub.add_parser("changes", help="detected changes awaiting verification")
    cmds = group.add_subparsers(dest="changes_command", required=True)
    p = cmds.add_parser("list")
    p.add_argument("--status", type=ChangeStatus)
    p.add_argument("--needs-verification", action="store_true")
    p.add_argument("--source")
    _paging(p)
    p.set_defaults(handler=_changes_list)
    p = cmds.add_parser("review")
    p.add_argument("change_id", type=_uuid)
    p.add_argument("--status", type=ChangeStatus, required=True)
    p.add_argument("--notes", required=True)
    _mutating(p)
    p.set_defaults(handler=_changes_review)


def _subject_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", help="source slug")
    parser.add_argument("--resource", type=_uuid, help="resource id")


def _add_rights(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    group = sub.add_parser("evidence", help="licence and permission evidence")
    cmds = group.add_subparsers(dest="evidence_command", required=True)
    p = cmds.add_parser("add")
    _subject_args(p)
    p.add_argument("--type", type=EvidenceType, required=True)
    p.add_argument("--summary", required=True)
    p.add_argument("--url")
    p.add_argument("--license")
    p.add_argument("--expires-at", type=_when)
    _mutating(p)
    p.set_defaults(handler=_evidence_add)
    p = cmds.add_parser("verify", help="a different person than the recorder must verify")
    p.add_argument("evidence_id", type=_uuid)
    _mutating(p)
    p.set_defaults(handler=_evidence_verify)

    group = sub.add_parser("rights", help="usage permissions (deny by default)")
    cmds = group.add_subparsers(dest="rights_command", required=True)
    p = cmds.add_parser("set")
    _subject_args(p)
    p.add_argument("--permission", type=PermissionKind, required=True)
    p.add_argument("--status", type=PermissionStatus, required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--evidence-id", type=_uuid)
    p.add_argument("--expires-at", type=_when)
    _mutating(p)
    p.set_defaults(handler=_rights_set)
    p = cmds.add_parser("expire", help="mark grants past their expiry date as expired")
    _mutating(p)
    p.set_defaults(handler=_rights_expire)


def _add_operations(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]
    group = sub.add_parser("scheduler", help="scheduled discovery (EXAMPILOT_SCHEDULER_ENABLED)")
    cmds = group.add_subparsers(dest="scheduler_command", required=True)
    cmds.add_parser("run-once").set_defaults(handler=_scheduler)
    cmds.add_parser("run", help="foreground loop until Ctrl+C").set_defaults(handler=_scheduler)

    group = sub.add_parser("admin-token", help="admin API credentials")
    cmds = group.add_subparsers(dest="token_command", required=True)
    p = cmds.add_parser("create")
    p.add_argument("name")
    p.add_argument("--role", type=AdminRole, required=True)
    p.add_argument("--expires-at", type=_when)
    _mutating(p)
    p.set_defaults(handler=_token_create)
    cmds.add_parser("list").set_defaults(handler=_token_list)
    p = cmds.add_parser("revoke")
    p.add_argument("name")
    _mutating(p)
    p.set_defaults(handler=_token_revoke)


def _acquire_run(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    actor = _actor(args)
    storage = ArtifactStorage(settings.storage_root)
    with factory() as session:
        outcome = acquisition_service.acquire_resource(
            session,
            storage,
            args.resource_id,
            initiated_by=actor,
            settings=settings,
            force_refresh=args.force,
        )
        session.commit()
        _emit(
            {
                "resource_id": str(outcome.resource_id),
                "acquisition_id": str(outcome.acquisition_id),
                "status": outcome.status,
                "artifact_id": str(outcome.artifact_id) if outcome.artifact_id else None,
                "content_checksum": outcome.content_checksum,
                "byte_size": outcome.byte_size,
                "quarantined": outcome.quarantined,
                "error_code": outcome.error_code,
            }
        )
    return 0 if outcome.status in ("succeeded", "not_modified") else 3


def _acquire_verify(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    storage = ArtifactStorage(settings.storage_root)
    with factory() as session:
        result = acquisition_service.verify_resource_artifact(session, storage, args.resource_id)
        session.commit()
        _emit(result)
        return 0 if result["integrity_ok"] else 4


def _acquire_work(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    storage = ArtifactStorage(settings.storage_root)
    executed = acquisition_service.drain_acquisition_jobs(
        factory,
        storage=storage,
        settings=settings,
        worker_id=f"cli:{uuid.uuid4().hex[:8]}",
        limit=args.limit,
    )
    print(f"executed {executed} acquisition job(s)")
    return 0


def _process_run(
    args: argparse.Namespace, factory: sessionmaker[Session], settings: Settings
) -> int:
    actor = _actor(args)
    storage = ArtifactStorage(settings.storage_root)
    with factory() as session:
        outcome = processing_service.process_resource(
            session,
            storage,
            args.resource_id,
            initiated_by=actor,
            force=args.force,
        )
        session.commit()
        _emit(
            {
                "resource_id": str(outcome.resource_id),
                "document_id": str(outcome.document_id),
                "status": outcome.status.value,
                "segment_count": outcome.segment_count,
                "skipped_unchanged": outcome.skipped_unchanged,
                "needs_ocr": outcome.needs_ocr,
                "quality_score": outcome.quality_score,
            }
        )
    return 0


def _add_acquisition_and_processing(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],  # pyright: ignore[reportPrivateUsage]
) -> None:
    acq = sub.add_parser("acquire", help="rights-gated resource acquisition")
    cmds = acq.add_subparsers(dest="acquire_command", required=True)
    p = cmds.add_parser("run")
    p.add_argument("resource_id", type=_uuid)
    p.add_argument("--force", action="store_true")
    _mutating(p)
    p.set_defaults(handler=_acquire_run)
    p = cmds.add_parser("verify")
    p.add_argument("resource_id", type=_uuid)
    p.set_defaults(handler=_acquire_verify)
    p = cmds.add_parser("work")
    p.add_argument("--limit", type=int, default=10, choices=range(1, 101), metavar="N")
    p.set_defaults(handler=_acquire_work)

    proc = sub.add_parser("process", help="preprocess acquired resource into text and segments")
    proc_cmds = proc.add_subparsers(dest="process_command", required=True)
    p = proc_cmds.add_parser("run")
    p.add_argument("resource_id", type=_uuid)
    p.add_argument("--force", action="store_true")
    _mutating(p)
    p.set_defaults(handler=_process_run)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-dev", help="import licences, exam registry, sources, resources")
    seed.add_argument("--link-report", type=Path)
    sources = sub.add_parser("import-sources", help="import/refresh the source registry")
    sources.add_argument("--file", type=Path, default=DEFAULT_REGISTRY_PATH)
    sources.add_argument("--link-report", type=Path)
    sub.add_parser("check-db", help="verify database connectivity")
    _add_sources(sub)
    _add_jobs_and_runs(sub)
    _add_resources(sub)
    _add_changes(sub)
    _add_rights(sub)
    _add_operations(sub)
    _add_acquisition_and_processing(sub)
    return parser


def _legacy(args: argparse.Namespace, settings: Settings) -> int:
    """seed-dev / import-sources / check-db, exactly as in Phase 1.1."""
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
    finally:
        engine.dispose()
    print(f"import committed ({report.summary()}); legend: +created ~updated =unchanged")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    try:
        if args.command in ("seed-dev", "import-sources", "check-db"):
            return _legacy(args, settings)
        handler = cast(Handler, args.handler)
        if not getattr(args, "needs_db", True):
            return handler(args, cast(sessionmaker[Session], None), settings)
        engine = create_db_engine(settings)
        try:
            return handler(args, create_session_factory(engine), settings)
        finally:
            engine.dispose()
    except (SeedFileError, RegistryValidationError, ImportFileError, CliError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValidationError as exc:
        print(f"invalid input: {exc.errors()[0]['msg']}", file=sys.stderr)
        return 1
    except AppError as exc:
        print(f"error ({exc.code}): {exc.message}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"database error ({type(exc).__name__}): {redact_text(str(exc)).splitlines()[0]}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
