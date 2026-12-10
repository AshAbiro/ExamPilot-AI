# Development setup

Windows users: [WINDOWS_SETUP.md](WINDOWS_SETUP.md) has a one-command setup.
This page covers the manual steps on any OS.

## Tools

| Tool | Version | Needed for |
|---|---|---|
| Git | any recent | everything |
| [uv](https://docs.astral.sh/uv/) | 0.11 or later | Python environment and dependencies |
| Python | 3.12 (uv installs it) | backend |
| PostgreSQL | 17 | backend database (local install **or** Docker) |
| Flutter | stable 3.47 or later (developed with 3.50.2 / Dart 3.14.2) | student app |
| JDK 17 + Android Studio | | Android builds |
| Xcode (macOS only) | | iOS builds |
| Visual Studio 2022+ "Desktop development with C++" | | Windows builds |
| Docker (optional) | Compose v2 | container stack |

## Backend

```bash
uv sync --frozen                       # creates .venv with Python 3.12 + locked deps
uv run python scripts/bootstrap_env.py # writes .env with random passwords (never overwrites)
```

### Database option A: local PostgreSQL (no Docker)

On macOS/Linux install PostgreSQL 17 (Homebrew `postgresql@17`, apt
`postgresql-17`) so that `pg_ctl` is on PATH, or point `EXAMPILOT_PG_BIN` at
its `bin` directory. Then:

```bash
uv run python scripts/localdb.py init        # cluster in .localdb/, 127.0.0.1 only, SCRAM
uv run python scripts/localdb.py start
uv run python scripts/localdb.py provision   # roles exampilot_owner/exampilot_app, DBs exampilot + exampilot_test
uv run python -m alembic -c backend/alembic.ini upgrade head
uv run python -m app.cli seed-dev            # development registry data (idempotent)
```

The default port is 54329 (`EXAMPILOT_LOCALDB_PORT`) so it does not clash
with an existing PostgreSQL.

### Database option B: Docker

```bash
docker volume create exampilot_pgdata
docker compose up -d --build
docker compose run --rm migrate python -m app.cli seed-dev
```

The compose database is not published to the host, so run backend tests
with option A (or adapt the URLs to a database you control whose name ends
in `_test`).

### Run the API

```bash
uv run uvicorn app.main:create_app --factory --app-dir backend --reload
```

Open http://127.0.0.1:8000/docs.

### Useful commands

```bash
uv run python -m app.cli check-db                         # can we connect?
uv run python -m app.cli import-sources                   # (re)import the source registry
uv run python -m data_pipeline.source_registry validate
uv run python -m data_pipeline.source_registry check-links --output data/metadata/link_report.json
uv run python -m app.cli import-sources --link-report data/metadata/link_report.json
```

`check-links` makes real HTTP requests to the 21 registry sites (politely:
one at a time, robots.txt respected). Run it only when you need fresh
status.

## Quality checks

```bash
uv run ruff format --check . && uv run ruff check .
uv run pyright
EXAMPILOT_REQUIRE_DB_TESTS=1 uv run pytest -q
uv run python scripts/integration_check.py   # migrate + seed + real server + HTTP tests
```

`pytest` refuses to run database tests against any database whose name
does not end in `_test`. With `EXAMPILOT_REQUIRE_DB_TESTS=1` a missing
database is a failure, not a skip.

## Flutter app

```bash
pwsh scripts/flutter_bootstrap.ps1   # generates android/ ios/ windows/ (needs PowerShell 7 on macOS/Linux)
cd apps/student_app
flutter pub get
flutter gen-l10n
flutter analyze
flutter test
flutter run                          # pick a device
flutter test integration_test --dart-define=API_BASE_URL=http://127.0.0.1:8000   # needs a running API
```

Server address: Settings screen, or `--dart-define=API_BASE_URL=...`.

## Editor

VS Code settings, recommended extensions, launch configurations and tasks
are in `.vscode/`. Git hooks: `uv run python -m pre_commit install`.
