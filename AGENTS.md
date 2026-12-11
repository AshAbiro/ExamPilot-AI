# AGENTS.md — instructions for AI coding agents

This file tells automated coding agents how to work in this repository.
Humans should read [CONTRIBUTING.md](CONTRIBUTING.md) as well.

## Project facts

- Backend: Python 3.12, FastAPI, SQLAlchemy 2.1, Alembic, PostgreSQL 17.
  Package roots: `backend/app` (import name `app`), `ai_engine`, `data_pipeline`.
- App: Flutter (stable) in `apps/student_app`; Riverpod 3, GoRouter, Dio.
- Single Python project: root `pyproject.toml` + `uv.lock`.
- Current phase: **1.2 closed (resource discovery); 1.3 (rights-gated acquisition) implemented; 1.4 (preprocessing) in progress; 1.9 backend accounts, the 1.5 question bank and the 1.10 exam engine (backend) implemented.** Nothing is downloaded or processed without approval and the matching per-operation permission; the scheduler and admin API are off by default. See docs/IMPLEMENTATION_CHECKPOINT.md.
  See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Commands (Windows; use `.venv/bin/python` elsewhere)

| Task | Command |
|---|---|
| Health of the toolchain | `powershell -File scripts/doctor.ps1` |
| Lint and types | `powershell -File scripts/lint.ps1` |
| Tests (needs local PostgreSQL) | `powershell -File scripts/test.ps1 [-Integration] [-Flutter]` |
| Run API | `powershell -File scripts/start.ps1` |
| New migration | `.venv\Scripts\python.exe -m alembic -c backend/alembic.ini revision --autogenerate -m "..."` |

Always invoke Python tools as `python -m <tool>` from `.venv`. On the
original development machine, Windows Smart App Control blocks console-script
`.exe` launchers and some binary wheels (see [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md)).

## Hard rules

1. Never delete user files, databases or Docker volumes. Never run
   `docker compose down -v` or `docker volume rm` outside CI.
2. Tests only touch databases whose name ends in `_test` (enforced in
   `backend/tests/conftest.py`). Do not bypass it.
3. Never commit, push, publish or configure git identity without the
   user's explicit permission.
4. Never make paid API calls or add paid services without authorisation.
   `EXAMPILOT_AI_PROVIDER` stays `none` unless the user says otherwise.
5. Do not scrape websites or download question banks. Do not bypass
   authentication, paywalls, rate limits or robots.txt.
6. Do not invent exam facts. Cite official sources with retrieval dates or
   leave fields empty and `unverified`.
7. Nothing becomes `approved` without verified rights. Do not loosen
   `services/resource_policy.py` or the `approved_requires_verified_rights`
   constraint.
8. Do not present ExamPilot as official IELTS (or any provider) material, or
   AI feedback as an official score.
9. No fake UI: no placeholder scores, sample results or non-functional
   controls.
10. Report results honestly: a skipped or blocked check is not a pass. Do
    not report CI as passing unless it actually ran green.

## Conventions

- Settings: `EXAMPILOT_*` environment variables (`backend/app/core/config.py`).
- Errors: raise `AppError` subclasses; the API returns `{"error": {...}}`.
- Enums are stored as strings with CHECK constraints; changing values needs
  a migration.
- Every user-visible Flutter string lives in both ARB files.
