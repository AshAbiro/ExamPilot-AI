# Requirements

Status key: **Done** (implemented and verified in Phase 1.1), **Written**
(implemented but not executed in this environment), **Planned**.

## Functional

| ID | Requirement | Status |
|---|---|---|
| F-1 | List exams with pagination and filters (category, family, availability, verification status, language, text search) | Done |
| F-2 | Show one exam with versions, sections, subjects and source citations | Done |
| F-3 | List and show resource metadata, hiding restricted/rejected/archived records | Done |
| F-4 | Liveness, readiness (DB + migration revision) and version endpoints | Done |
| F-5 | Registry of the eight initial exams; no invented format facts | Done (IELTS partly verified; universities unverified) |
| F-6 | Registry of the 21 initial sources with type classification and link status | Done |
| F-7 | Idempotent import of registries | Done |
| F-8 | Review workflow for resources with audit trail; approval requires verified rights | Done (service + DB constraint; no reviewer UI yet) |
| F-9 | Flutter app: home, exams list, exam detail, practice, AI tutor, progress, settings, server status | Written |
| F-10 | App: English and Bangla UI, light/dark/system theme, configurable server address | Written |
| F-11 | App: adaptive navigation for phone, tablet and desktop | Written |
| F-12 | Practice sessions with licensed content | Planned (1.3–1.4) |
| F-13 | AI writing and speaking feedback | Planned (1.5–1.7) |
| F-14 | AI tutor | Planned (1.8) |
| F-15 | Accounts and progress tracking | Planned (1.9–1.10) |
| F-16 | Reviewer dashboard | Planned (1.11) |

## Non-functional

| ID | Requirement | Status |
|---|---|---|
| N-1 | Platforms: Android, iOS, Windows (Flutter); backend on Linux containers | Written (CI builds defined, not yet run) |
| N-2 | No secrets in code, logs or API responses | Done (redaction + tests) |
| N-3 | Least-privilege database access | Done |
| N-4 | Consistent, non-leaking error responses with request IDs | Done |
| N-5 | Strict typing and linting (Pyright strict, ruff; Dart analyzer) | Done (Python: ruff + Pyright strict; Dart: `flutter analyze` clean) |
| N-6 | Automated tests against real PostgreSQL; destructive tests only on `*_test` databases | Done |
| N-7 | Reproducible environments (lock file, pinned tools, Docker) | Done (Docker not run locally) |
| N-8 | Accessibility: 48 dp touch targets, text scaling, semantics, not colour-only status | Written (needs device testing) |
| N-9 | Performance: list endpoints indexed and paginated (max 100 per page) | Done |
| N-10 | Data protection: minimal personal data, documented retention | Policy written; no personal data collected yet |
| N-11 | AI: provider-neutral, timeouts, retries, cost tracking, no paid calls without approval | Done (abstraction only) |
| N-12 | Licensing: unknown rights default to not allowed; public availability ≠ permission | Done |

## Constraints

- No scraping or bulk downloading in Phase 1.1; no bypassing logins,
  paywalls, rate limits or robots.txt.
- No paid services or paid AI calls without explicit authorisation.
- No claim of official status or examiner equivalence.
- No claim of legal or regulatory compliance.
