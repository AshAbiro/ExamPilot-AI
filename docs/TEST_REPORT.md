# Test report

Latest local run: **2026-12-10**, on the development machine described in
[ENVIRONMENT_AUDIT.md](ENVIRONMENT_AUDIT.md) (Windows 11, Smart App Control
on). Only checks that actually ran are marked PASS. A check that could not
run is BLOCKED or NOT RUN, never PASS.

## Summary

| Check | Command | Result |
|---|---|---|
| Python format | `ruff format --check .` (126 files) | PASS |
| Python lint | `ruff check .` | PASS |
| Python types | Pyright, strict mode | PASS: 0 errors, 0 warnings |
| Source registry | `python -m data_pipeline.source_registry validate` | PASS: 21 sources |
| Python tests | `scripts/test.ps1` with `EXAMPILOT_REQUIRE_DB_TESTS=1` | PASS: **216 passed, 4 skipped** |
| Live API check | `scripts/test.ps1 -Integration` (migrate, seed, start API, test over HTTP) | PASS: 4 passed |
| Migrations | upgrade → downgrade → upgrade on `exampilot_test`; `alembic check` | PASS: no drift |
| Dependency audit | `pip-audit` on exported, hash-pinned requirements | PASS: no known vulnerabilities (32 runtime / 80 with dev) |
| Pre-commit hooks | `pre-commit run` (local hooks run from `.venv`) | PASS |
| Flutter dependencies | `flutter pub get` | PASS: 77 packages; `pubspec.lock` committed |
| Flutter localisation | `flutter gen-l10n` | PASS: English and Bangla |
| Flutter static analysis | `flutter analyze` | PASS: no issues |
| Dart format | `dart format --set-exit-if-changed` (47 files) | PASS: 0 changed |
| ARB parity | one-off script: same keys and placeholders in `app_en.arb` / `app_bn.arb` (104 messages) | PASS (script); the Dart test has not run |
| Flutter unit and widget tests | `flutter test` | **BLOCKED**: Smart App Control blocks the unsigned engine tools (`flutter_tester.exe`, `impellerc.exe`) |
| Flutter integration test | `flutter test integration_test` | **BLOCKED**: needs a device or desktop build |
| Android build | `flutter build apk` | **BLOCKED**: no Java or Android SDK, about 2.3 GB of free disk |
| Windows app build | `flutter build windows` | **BLOCKED**: no Visual Studio C++ tools; engine binaries blocked by Smart App Control |
| iOS build | `flutter build ios --no-codesign` | **BLOCKED** on Windows (needs macOS and Xcode); defined in CI but **NOT RUN** |
| Docker image and compose stack | `docker compose up` | **BLOCKED**: Docker is not installed |
| GitHub Actions CI | `.github/workflows/*.yml` | **NOT RUN**: nothing has been committed or pushed |

## Python tests by area

| Area | Tests | Covers |
|---|---:|---|
| `backend/tests` | 126 | API endpoints, pagination and filters, error envelope, middleware and security headers, settings and production safety checks, log redaction, DB constraints, least-privilege roles, migrations, registry import, resource policy |
| `ai_engine/tests` | 32 | Provider protocols, gateway timeouts and retries, structured-output validation, usage and cost tracking, mock provider |
| `data_pipeline/tests` | 58 | Source registry validation, URL and SSRF policy, robots.txt handling, file-type sniffing, hashing, acquisition limits |
| `tests/integration` | 4 | Live HTTP checks; skipped in the plain run, executed by `-Integration` (4 passed) |
| **Total** | **220** | 216 passed + 4 skipped in the plain run |

Database tests use only `exampilot_test`. `backend/tests/conftest.py` refuses
any database whose name does not end in `_test`.

## Flutter tests written but not executed

| File | Tests |
|---|---:|
| `test/core/api_client_test.dart` | 8 |
| `test/core/app_config_test.dart` | 3 |
| `test/features/exam_models_test.dart` | 5 |
| `test/features/settings_controller_test.dart` | 5 |
| `test/l10n/arb_parity_test.dart` | 2 |
| `test/widget/exams_screen_test.dart` | 8 |
| `test/widget/navigation_test.dart` | 9 |
| `test/widget/server_status_test.dart` | 3 |
| `test/widget_test.dart` | 1 |
| `integration_test/app_test.dart` | 2 |

These files pass `flutter analyze`, so they type-check against the app. That
does **not** show that they pass. The first real run will be in CI (the
`analyze-test` job) or on a machine where Flutter can execute.

## Problems found and fixed while testing

- A `.gitignore` rule `models/` also ignored `backend/app/models/`, so the ORM
  models would not have been committed. Ruff also skipped them, because it
  respects `.gitignore`. The rule is now `/models/`. A regression test
  (`test_source_code_is_not_git_ignored`) fails with the old rule, and the
  models directory now passes `ruff format`.
- `dart analyze` found a non-exhaustive `DioExceptionType` switch
  (`transformTimeout`), a return-type error in the JSON reader, and the
  deprecation of `package:flutter/material.dart` in Flutter 3.47+. The app
  now uses `material_ui` and `cupertino_ui`.
- `scripts/doctor.ps1` lost native exit codes when output was truncated. It
  now captures output before reading `$LASTEXITCODE`.
- The Docker PostgreSQL init script is sourced by the official entrypoint.
  It now runs in a subshell, so `set -eu` cannot leak into the entrypoint.
- The Docker CI check for an unpublished PostgreSQL port now accepts both
  Compose behaviours (an error, or `:0`).

## How to reproduce

```powershell
powershell -File scripts/lint.ps1
$env:EXAMPILOT_REQUIRE_DB_TESTS = '1'
powershell -File scripts/test.ps1 -Integration
# with Flutter installed and allowed to run:
powershell -File scripts/test.ps1 -Flutter
```

## Phase 1.2 (2026-12-11)

See [RESOURCE_DISCOVERY_TEST_REPORT.md](RESOURCE_DISCOVERY_TEST_REPORT.md).
