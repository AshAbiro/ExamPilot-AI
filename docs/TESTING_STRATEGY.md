# Testing strategy

## Principles

- Test against **real PostgreSQL**, not SQLite: constraints, partial
  indexes and array/JSONB types are part of the behaviour.
- Destructive tests run **only** on a database whose name ends in `_test`.
  `backend/tests/conftest.py` stops the run otherwise.
- A skipped test is not a passed test. CI and `scripts/test.ps1` set
  `EXAMPILOT_REQUIRE_DB_TESTS=1`, so a missing database fails the run.
- No real network calls in unit tests (link-checker tests use an
  in-process mock transport); no paid AI calls anywhere; no personal data
  or real recordings in fixtures.
- Never weaken a test to make it pass.

## Layers

| Layer | Where | What | Runs in |
|---|---|---|---|
| Unit (Python) | `backend/tests`, `ai_engine/tests`, `data_pipeline/tests` | Config safety rules, logging redaction, error envelopes, middleware headers, licensing policy, URL/SSRF policy, file sniffing, checksums, AI gateway (retries, timeouts, structured output, usage) | `pytest`, CI |
| Database | `backend/tests` (`db` fixtures) | Migrations up/down, model–migration sync, CHECK constraints, partial unique indexes, least-privilege role, seed idempotency | `pytest` with PostgreSQL, CI service container |
| API | `backend/tests/test_api_*.py` | Every endpoint through the ASGI app: pagination, filters, 404/422 envelopes, hidden statuses, no internal fields | `pytest`, CI |
| Live integration | `tests/integration` via `scripts/integration_check.py` | Migrate → seed → start real uvicorn → HTTP tests → stop | local, CI |
| Flutter unit | `apps/student_app/test/core`, `test/features` | API client failure mapping, JSON parsing, settings persistence, URL validation | `flutter test`, CI |
| Flutter widget | `apps/student_app/test/widget` | Adaptive navigation (phone/tablet/desktop), exams list/detail/empty/error/retry/pagination, server status, settings, Bangla locale, no fake UI | `flutter test`, CI |
| Localisation | `test/l10n/arb_parity_test.dart` | English and Bangla files have the same keys and placeholders | `flutter test`, CI |
| Flutter integration | `apps/student_app/integration_test` | Real app against a running seeded backend | manual / device |
| Builds | CI | Android debug APK, Windows release, iOS unsigned | CI |
| Container | CI `docker.yml` | Image build, compose up, readiness, seed, DB not published, non-root, volume survives `down -v` | CI |
| Static | ruff, Pyright strict, `flutter analyze`, `dart format` | | local, CI, pre-commit |
| Supply chain | pip-audit, dependency review, Dependabot | | CI |

## Running

```powershell
powershell -ExecutionPolicy Bypass -File scripts/test.ps1               # Python tests
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Integration  # + live API
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Flutter      # + flutter test (if installed)
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Coverage
```

Results of the latest local run: [TEST_REPORT.md](TEST_REPORT.md).

## Next steps

- Coverage thresholds once feature code lands (Phase 1.3+).
- Golden tests for key screens in light/dark and both languages.
- Accessibility checks (`meetsGuideline` for tap targets, contrast, labels).
- Load test for list endpoints before launch.
- AI evaluation sets with regression thresholds (Phase 1.5+).
