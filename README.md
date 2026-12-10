# ExamPilot AI

ExamPilot AI is a study companion for IELTS and university admission tests,
built for learners in Bangladesh first, in English and Bangla (with Banglish
input planned). It has a Flutter app for Android, iOS and Windows and a
FastAPI backend.

> **Status: Phase 1.1 (project foundation).** The backend, database, exam and
> resource registries, AI provider abstraction and data-pipeline foundations
> are in place and tested. The Flutter app passes `flutter analyze`, but its
> tests and builds have not run yet: the development machine's Smart App
> Control blocks Flutter's engine binaries, and CI has not run because the
> repository has not been pushed. Nothing here is production-ready. See
> [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

ExamPilot AI is an independent project. It is not affiliated with, endorsed
by or connected to IELTS, the British Council, IDP, Cambridge University
Press & Assessment or any university. Feedback from the app will never be
an official score.

## What works today

| Area | State |
|---|---|
| REST API: `/`, `/health`, `/ready`, `/api/v1/version`, `/api/v1/exams`, `/api/v1/resources` (paginated, filtered) | Implemented and tested |
| PostgreSQL 17 schema with Alembic migrations (exams, versions, sections, subjects, topics, sources, licences, resource records, acquisitions, verification records) | Implemented and tested |
| Exam registry: IELTS Academic, IELTS General Training, BRACU, NSU, AIUB, IUB, EWU, UIU | IELTS format partly verified from ielts.org; university formats deliberately **not** filled in (unverified) |
| Resource source registry: 21 sources, link checker, importer | Implemented; no content downloaded |
| Licensing workflow: nothing is approved without verified rights (enforced in code **and** by a database constraint) | Implemented and tested |
| AI provider abstraction (text, structured output, STT, TTS, embeddings, pronunciation) | Interfaces and a test-only mock; **no real provider connected** |
| Flutter app (8 screens, English/Bangla, light/dark, adaptive navigation) | `flutter analyze` clean (Flutter 3.50.2). **Tests and builds not run here**: Windows Smart App Control blocks the Flutter engine's unsigned binaries on the development machine; CI runs them |
| Docker image + compose stack | Written. **Not run here** (Docker not installed); verified by CI once pushed |
| GitHub Actions CI | Written. **Has not run yet** (the repository has not been pushed) |

## Repository layout

```
apps/student_app/      Flutter app (Android, iOS, Windows)
apps/admin_dashboard/  Reviewer dashboard (planned)
backend/               FastAPI app (backend/app), Alembic migrations, tests
ai_engine/             Provider-neutral AI layer
data_pipeline/         Source registry, acquisition safety, validation, dedup
data/                  Local pipeline working area (contents never committed)
infrastructure/        Dockerfile, PostgreSQL init, deployment notes
scripts/               setup/start/stop/test/lint/doctor (PowerShell) + helpers
tests/integration/     Live HTTP tests against a running API
docs/                  Project documentation
```

## Quick start (Windows)

Requirements: Git, [uv](https://docs.astral.sh/uv/), PowerShell 5.1 or later.
About 1 GB of free disk for the backend and local PostgreSQL.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/doctor.ps1   # what is installed?
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1    # venv, .env, local PostgreSQL, migrations, seed
powershell -ExecutionPolicy Bypass -File scripts/start.ps1    # API on http://127.0.0.1:8000
```

Then open http://127.0.0.1:8000/docs (interactive API docs) or
http://127.0.0.1:8000/api/v1/exams.

`setup.ps1` downloads the signed PostgreSQL 17 portable binaries (about
390 MB) into `.localdb/`; the server listens on 127.0.0.1 only. Use
`-SkipDatabase` to skip this (for example if you use Docker instead).
Details, including machines with Smart App Control: [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md).

macOS and Linux: [docs/DEVELOPMENT_SETUP.md](docs/DEVELOPMENT_SETUP.md).

### The Flutter app

Install Flutter (stable), then:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/flutter_bootstrap.ps1   # generates android/ ios/ windows/
cd apps/student_app
flutter run -d windows                    # or an Android emulator
```

The app talks to `http://127.0.0.1:8000` (Android emulator:
`http://10.0.2.2:8000`). Change it in Settings or with
`--dart-define=API_BASE_URL=...`. iOS builds need macOS with Xcode. See
[docs/ANDROID_SETUP.md](docs/ANDROID_SETUP.md) and [docs/IOS_SETUP.md](docs/IOS_SETUP.md).

### Docker

```powershell
docker volume create exampilot_pgdata   # once: data volume compose can never delete
docker compose up -d --build
```

See [docs/DEPLOYMENT_STRATEGY.md](docs/DEPLOYMENT_STRATEGY.md) for backups and restores.

## Checks

```powershell
powershell -ExecutionPolicy Bypass -File scripts/lint.ps1                 # ruff, pyright (strict), registry
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Integration    # pytest + live API test
```

Latest local results: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## Documentation
- Phase 1.2 (resource discovery): [implementation](docs/PHASE_1_2_IMPLEMENTATION.md), [verification](docs/PHASE_1_2_VERIFICATION.md), [source directory](docs/SOURCE_DIRECTORY.md), [security](docs/RESOURCE_SECURITY.md), [API](docs/RESOURCE_API_REFERENCE.md).

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/API_REFERENCE.md](docs/API_REFERENCE.md) and
[docs/ROADMAP.md](docs/ROADMAP.md). Contributors: [CONTRIBUTING.md](CONTRIBUTING.md),
[AGENTS.md](AGENTS.md). Security reports: [SECURITY.md](SECURITY.md).

## Licence

No licence has been chosen yet, so all rights are reserved by the project
owner. Third-party educational materials referenced by the registry remain
the property of their owners; see [docs/DATA_LICENSING_POLICY.md](docs/DATA_LICENSING_POLICY.md).
