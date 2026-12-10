# Known limitations (Phase 1.1)

## Not verified in this environment

| Item | Why | How it will be verified |
|---|---|---|
| Flutter unit/widget tests (`flutter test`) | Smart App Control blocks the Flutter engine's unsigned binaries (`flutter_tester.exe`, `impellerc.exe`) on the development machine. Verified by attempting the run | CI `flutter` workflow, or a machine without Smart App Control |
| Android build | No Android SDK or JDK (about 2.4 GB free disk), and the engine binaries are blocked | CI `build-android` |
| Windows desktop build | No Visual Studio C++ tools, and the engine binaries are blocked | CI `build-windows` |
| iOS build | Requires macOS; cannot be done on Windows | CI `build-ios` on a macOS runner (unsigned) |
| Docker image and compose stack | Docker is not installed | CI `docker` workflow |
| GitHub Actions workflows | The repository has not been pushed (no remote, no commits: committing and pushing need the owner's authorisation) | First push |
| `scripts/flutter_bootstrap.ps1` | Needs Flutter | CI build jobs run it |

What *was* checked for the Flutter code, using Flutter 3.50.2's own tool
run from source with Dart 3.14.2: `flutter pub get` (77 packages
resolved; `pubspec.lock` added), `flutter gen-l10n` (English and Bangla
generated), **`flutter analyze`: no issues**, and `dart format`: no changes
needed. A one-off script confirmed the English and Bangla ARB files have
the same keys and placeholders (the Dart test for this has not run). None
of this replaces running `flutter test`.

## Functional gaps (by design for this phase)

- No authentication, accounts or write endpoints.
- No practice content, scoring, AI feedback, tutor or progress tracking.
  The app shows these as "not available yet".
- No real AI provider; `ai_engine` has interfaces and a test-only mock.
- University admission test formats are not filled in (not verified).
  IELTS format is partially verified (section timings, Listening/Reading
  question counts) from ielts.org on 2026-12-10.
- The source registry has not been reviewed for rights; every source is
  `discovered` and acquisition is disabled. Four sources were unreachable
  and two are disallowed by robots.txt (see [RESOURCE_REGISTRY.md](RESOURCE_REGISTRY.md)).
- No application-level rate limiting; rely on the gateway in front of the API.
- Banglish input handling is planned, not implemented.
- Bangla UI strings were written without native-speaker review.

## Environment-specific notes

- On the development machine, Windows Smart App Control forces pure-Python
  SQLAlchemy and psycopg. Production containers use the normal compiled
  wheels. Behaviour is the same; local performance is lower.
- Pre-commit hooks were run on selected files only (nothing is staged or
  committed yet).

## Technical debt to revisit

- Synchronous database access; revisit if profiling shows thread-pool
  pressure.
- Access logs do not yet include user identity (there are no users).
- `updated_at` is maintained by the ORM, not a database trigger, so raw SQL
  updates do not refresh it.

## Phase 1.2

- Flutter tests cannot run on this machine (Smart App Control); only `flutter analyze` ran locally. They run in CI (49 passed on `0500a88`).
- dependency-review cannot run: the repository's dependency graph is disabled (HTTP 403 from the API). `pip-audit` in the backend workflow still runs and passes.
- BRACU's sitemap returns 403 to the bot; NSU admissions disallows bots; several BD government sites were unreachable on 2026-12-10.
- GitHub discovery is unauthenticated (60 requests/hour per IP); quota was exhausted during verification.
- Sitemap entries have no titles; titles fall back to the URL path until a reviewer edits them.
- Classification is rule-based and English/Bangla keyword driven; low-confidence labels are common.
- Admin API has no user accounts or token rotation; keep it local-only.
