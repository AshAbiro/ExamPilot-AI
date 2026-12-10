# Project status

Last updated: **2026-12-11**

**Current phase: 1.2 (resource discovery): implemented and verified on branch
`feature/phase-1.2-resource-discovery`, pull request
[#2](https://github.com/AshAbiro/ExamPilot-AI/pull/2) — not merged.**

**Verdict: READY WITH DOCUMENTED EXTERNAL LIMITATIONS** (details in
[PHASE_1_2_VERIFICATION.md](PHASE_1_2_VERIFICATION.md)).

CI on commit `0500a88`: backend, flutter (tests plus Android, Windows and iOS
unsigned builds) and docker are green. dependency-review fails because the
repository's dependency graph is disabled (a repository setting, not code).
This closes the Phase 1.1 blockers below that depended on CI (Flutter tests and
builds, Docker stack, CI itself). The native Bangla review is still open.

**Phase 1.3 (bulk acquisition) has not been started.**

The sections below are the Phase 1.1 record of 2026-12-10, kept for history.

## Phase 1.1 deliverables (2026-12-10)

| Area | State | Evidence |
|---|---|---|
| A. Environment audit | Done | [ENVIRONMENT_AUDIT.md](ENVIRONMENT_AUDIT.md), `scripts/doctor.ps1` |
| B. Monorepo structure | Done | Top-level folders with a README in each |
| C. FastAPI endpoints | Done, verified | 216 Python tests pass; live API check passes |
| D. PostgreSQL schema and migrations | Done, verified | Migration `0001` up/down/up; `alembic check` clean; least-privilege roles tested |
| E. Exam registry | Done, verified | 8 exams; IELTS facts cite ielts.org (2026-12-10); university formats empty and `unverified` |
| F. Source registry and safety | Done, verified | 21 sources validated; link check run; SSRF, robots.txt and file-type safeguards tested |
| G. Flutter app | Written, analysed; **not run** | `flutter analyze`: no issues; `flutter test`: BLOCKED |
| H. Design tokens | Done; not seen rendered | `lib/core/theme/tokens.dart`, light and dark themes |
| I. AI provider abstraction | Done, verified | 32 tests; mock provider for tests only; provider is `none` |
| J. Security | Done for this phase | Secret redaction, security headers, error envelope, production checks, DB roles, `pip-audit` clean |
| K. Docker | Written; **not run** | Docker not installed; CI smoke test defined |
| L. VS Code and scripts | Done, verified on Windows | setup, start, stop, test, lint, doctor |
| M. Tests | Python: run; Flutter: written, not run | [TEST_REPORT.md](TEST_REPORT.md) |
| N. CI | Written; **not run** | Four workflows and Dependabot; nothing pushed |
| O. Git | Repository initialised on `main` | No commits, no remote, no identity configured |
| P. Documentation | Done | `README.md`, `docs/` |

## Phase 1.1 platform status (2026-12-10)

| Target | Status | Reason |
|---|---|---|
| Backend on Windows (local PostgreSQL) | **PASS** | Lint, types, 216 tests and the live API check all ran |
| Flutter static analysis | **PASS** | `flutter analyze` and `dart format` ran with Flutter 3.50.2 |
| Flutter unit and widget tests | **BLOCKED** | Smart App Control blocks the Flutter engine tools on this machine |
| Android | **BLOCKED** | No JDK or Android SDK; about 2.3 GB of free disk |
| Windows desktop app | **BLOCKED** | No Visual Studio C++ tools; engine tools blocked |
| iOS | **BLOCKED** on Windows; **NOT TESTED** in CI | Needs macOS and Xcode; the CI job has not run |
| Docker compose stack | **BLOCKED** | Docker is not installed |
| GitHub Actions CI | **NOT RUN** | Nothing committed or pushed |

## Blockers to accept Phase 1.1

1. Run the Flutter tests and builds. Either push to GitHub so the `flutter`
   workflow runs, or use a machine where Flutter's engine tools can execute
   and with at least 15 GB free.
2. Run the Docker stack: the `docker` workflow in CI, or Docker Desktop
   locally.
3. Get all CI workflows green. That needs the user's permission to commit
   and push.
4. Have a native speaker review the Bangla strings (planned for Phase 1.2,
   but worth starting early).

## Decisions waiting for the user (current)

- Whether to merge PR #2 into `main` (not merged without explicit approval).
- Whether to enable the repository's dependency graph so dependency-review can run.
- Whether to free disk space and install the Flutter and Android toolchains
  on this machine, or rely on CI.
- Choice of AI provider and budget (Phase 1.5). Until then the provider
  stays `none`.

## Phase 1.2 (2026-12-11)

Implemented, verified locally and in CI; see [PHASE_1_2_VERIFICATION.md](PHASE_1_2_VERIFICATION.md).
Open items, all external: GitHub API sources depend on the unauthenticated quota (no token is
used); BRACU's sitemap refuses the bot (HTTP 403, not bypassed); NSU disallows it in robots.txt
(respected); dependency-review needs the repository's dependency graph enabled; no resource is
approved yet — approval needs a human reviewer with real licence evidence; native Bangla review.
