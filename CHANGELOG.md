# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added — Phase 1.1 project foundation (2026-12-10)

- Monorepo layout: `apps/`, `backend/`, `ai_engine/`, `data_pipeline/`,
  `data/`, `infrastructure/`, `scripts/`, `docs/`.
- FastAPI backend (modular monolith) with an app factory, typed settings,
  production safety checks, structured logging with secret redaction,
  request IDs, security headers and a consistent error envelope.
- Endpoints: `GET /`, `/health`, `/ready`, `/api/v1/version`,
  `/api/v1/exams`, `/api/v1/exams/{exam_slug}`, `/api/v1/resources`,
  `/api/v1/resources/{resource_id}` with pagination and filters.
- PostgreSQL 17 schema and the first Alembic migration (`0001`): exams,
  exam versions and sections, subjects, topics, sources, resource licences,
  resource records, acquisitions and verification records.
- Licensing safeguards: review workflow with allowed transitions; approval
  requires verified rights (service check plus database constraint);
  restricted, rejected and archived records are hidden from public endpoints.
- Exam registry seed for IELTS Academic, IELTS General Training, BRACU, NSU,
  AIUB, IUB, EWU and UIU. IELTS sections cite ielts.org (retrieved
  2026-12-10); university formats are left empty and marked unverified.
- Source registry of 21 candidate sources with validation, a robots.txt-aware
  link checker, and an idempotent importer.
- Data-pipeline foundations: SSRF-safe URL policy, acquisition limits,
  file-type sniffing, SHA-256 duplicate detection, audit records.
- AI engine abstraction: capability protocols, gateway with timeouts,
  retries, structured-output validation, usage tracking and cost
  estimation; deterministic mock provider for tests only.
- Flutter student app: Riverpod, GoRouter, Dio, Material 3 light/dark
  themes, design tokens, English and Bangla localisation, adaptive
  navigation (bar/rail), eight screens, exam registry connected to the API,
  unit/widget/integration tests.
- Docker: backend image (non-root, health check), compose stack with
  PostgreSQL (pgvector image), one-shot migration service, external data
  volume, internal database network.
- Local tooling: Docker-free PostgreSQL manager (`scripts/localdb.py`),
  PowerShell scripts (setup, start, stop, test, lint, doctor), VS Code
  settings, pre-commit hooks.
- CI workflows: backend (lint, types, tests with PostgreSQL, live API check,
  pip-audit), Flutter (analyze, test, Android/Windows/iOS builds), Docker
  compose smoke test, dependency review, Dependabot.
- Documentation set under `docs/`.

- Tests that the runtime database role cannot run DDL (`test_db_roles.py`).
- Dev dependency `pre-commit-hooks`, so all pre-commit hooks run locally
  from `.venv`.
- Status documents: `PROJECT_STATUS.md`, `ENVIRONMENT_AUDIT.md`,
  `TEST_REPORT.md`.

### Changed

- The Flutter app uses `material_ui` and `cupertino_ui` instead of the
  deprecated `package:flutter/material.dart` (Flutter 3.47+); it requires
  Flutter 3.47 or later.

### Fixed

- `.gitignore` pattern `models/` also matched `backend/app/models/`; it is
  now anchored to the repository root, with a regression test. Ruff had
  skipped that folder as a result; it is now formatted and linted.
- Non-exhaustive `DioExceptionType` handling (`transformTimeout`) in the
  API client.
- The PostgreSQL init script runs in a subshell, so its shell options do
  not leak into the official entrypoint that sources it.
- `scripts/doctor.ps1` no longer reports false failures when a tool's
  output is truncated.

## [Unreleased] — Phase 1.2: resource discovery
- Source registry v2 with 120 candidate sources and a dated link-check report.
- Discovery engine (sitemap, feed, direct URL, bounded HTML links, GitHub, Hugging Face, manual, CSV/JSON import) with SSRF, robots.txt, redirect, size and rate controls.
- Rule-based classification, deduplication, change detection, snapshots, run history.
- Deny-by-default rights with evidence, four-eyes grants, expiry and quarantine.
- PostgreSQL job queue and opt-in scheduler; authenticated local-only admin API; operator CLI; CSV/JSON export.
- Public sources/taxonomy API; **public resource visibility tightened** to approved + public display permitted.
- Flutter resource explorer (en/bn). Migration 0002.
- CI: discovery CLI smoke test and offline benchmark steps.

### Fixed — Phase 1.2 CI run (2026-12-11)
- Live API integration test expected a public seed resource; under the tightened visibility policy none is public, so it now asserts an empty public list and checks `/api/v1/sources`.
- Resources widget test tapped a filter chip that starts off-screen on phones; it now scrolls it into view first.
