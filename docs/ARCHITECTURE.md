# Architecture

## Overview

```
 Flutter app (Android · iOS · Windows)
   Riverpod state · GoRouter · Dio
             │  HTTPS / JSON  (/api/v1)
             ▼
 FastAPI backend — modular monolith (backend/app)
   api/ → services/ → repositories/ → models/ (SQLAlchemy 2.1)
   core/: config · logging · errors · middleware · request context
             │                          │
             ▼                          ▼
   PostgreSQL 17               ai_engine (provider-neutral)
   (Alembic migrations)        gateway · protocols · usage · retry
                                         │
                                         ▼ (future phases, authorised only)
                               cloud / local AI providers

 data_pipeline (offline tooling): source registry · link checker ·
 URL/SSRF policy · file-type validation · checksums · audit
```

One deployable backend keeps operations simple while the domain is still
taking shape. Code is split by layer today and will be split by module as
features land (see `backend/app/modules/README.md`).

## Backend

| Layer | Folder | Responsibility |
|---|---|---|
| Entry | `main.py` | `create_app(settings)` factory: middleware, CORS, routers, exception handlers, lifespan (engine creation and disposal) |
| API | `api/` | Routing, parameter validation, response models. No business logic |
| Services | `services/` | Use cases and policy (`resource_policy.py` decides visibility and approval) |
| Repositories | `repositories/` | Queries (filters, pagination, `LIKE` escaping) |
| Models | `models/` | SQLAlchemy ORM; enums stored as strings with CHECK constraints |
| Schemas | `schemas/` | Pydantic request/response models; the public contract |
| Core | `core/` | Settings, logging, errors, middleware |

Request flow: `RequestContextMiddleware` (request ID, access log, catch-all
500 without internals) → `SecurityHeadersMiddleware` → CORS → router →
dependency-injected session (one per request) → service → repository.

Key decisions:

- **Synchronous SQLAlchemy** with a small pool (FastAPI runs sync endpoints
  in a thread pool). Simple, well-tested, and the workload is light; can
  move to async later if profiling shows a need.
- **psycopg 3** driver. Statement timeout and connect timeout are set on
  every connection.
- **Two database roles**: runtime (`exampilot_app`, DML only) and owner
  (`exampilot_owner`, DDL for migrations).
- **Enums as VARCHAR + CHECK** instead of native PostgreSQL enums: adding a
  value is a simple migration and the API layer validates values anyway.
- **Errors**: one envelope for all non-2xx responses; validation errors are
  sanitised so user input is never reflected.
- **Configuration**: `pydantic-settings`, `EXAMPILOT_` prefix, `.env` for
  local development only. Production refuses unsafe settings at start-up.
- **Logging**: structlog, JSON in production, console in development;
  secret keys and credentials in text are redacted.

## Database

See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). Migrations live in
`backend/migrations/versions`. The API checks at `/ready` that the database
is at the revision the code expects. Migrations run as a separate step
(`alembic upgrade head`, or the compose `migrate` service), never inside the
API process.

## Exam and resource registries

- **Exam registry**: exams → versions (one current) → sections; exams ↔
  subjects; subjects → topics (hierarchical). Every fact has a
  verification status and source citations.
- **Resource registry**: sources (organisations/sites) → resource records
  (individual items) with licence, rights flags, review status and
  acquisition status; acquisition attempts and review decisions are
  append-only audit tables.
- Seeds are YAML files validated by strict Pydantic schemas and imported
  idempotently (`python -m app.cli seed-dev`). The importer never
  overwrites curated review state.

## AI engine

See [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md). Application code depends on
capability protocols, not vendor SDKs.

## Data pipeline

See [RESOURCE_REGISTRY.md](RESOURCE_REGISTRY.md) and
[DATA_LICENSING_POLICY.md](DATA_LICENSING_POLICY.md). In Phase 1.1 it only
validates and link-checks the registry; nothing is downloaded.

## Flutter app

```
lib/
  main.dart                 ProviderScope (no automatic retries), SharedPreferences
  app/                      MaterialApp.router, adaptive shell
  core/
    config/                 API base URL defaults and validation
    network/                Dio client → Result<T> (typed failures, never throws)
    errors/                 AppFailure hierarchy, Result
    routing/                GoRouter: StatefulShellRoute (5 branches) + settings, status
    settings/               Theme, language, server address (persisted)
    theme/                  Design tokens, Material 3 light/dark themes
    localization/           ARB files (en, bn); generated code is not committed
  features/
    home/ exams/ practice/ ai_tutor/ progress/ settings/ backend_status/
  shared/widgets/           Loading/empty/error views, status tags, page layout
```

- **State**: Riverpod 3. Network results are typed (`Result<T>`); providers
  turn failures into `AsyncError(AppFailure)` and screens map each failure
  type to a localised message with a "Try again" action.
- **Navigation**: bottom `NavigationBar` below 600 dp, `NavigationRail`
  from 600 dp, extended (labelled) rail from 1200 dp. Settings and server
  status are pushed above the shell.
- **Server address**: default `http://127.0.0.1:8000` (Android emulator:
  `http://10.0.2.2:8000`), overridable at build time
  (`--dart-define=API_BASE_URL`) or in Settings (validated, persisted).
- **Honest UI**: features that are not built (practice, AI tutor,
  progress) show an explanation, not sample content or dead buttons.

## Deployment shape

Container image for the API, a one-shot migration job, managed PostgreSQL.
See [DEPLOYMENT_STRATEGY.md](DEPLOYMENT_STRATEGY.md).

## Phase 1.2 additions

Discovery layers and data flow: see [RESOURCE_DISCOVERY_ARCHITECTURE.md](RESOURCE_DISCOVERY_ARCHITECTURE.md).
