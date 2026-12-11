# Project Completion Status

Last updated: **2026-12-11**
Active branch: `feature/complete-exampilot`

## Phase Overview

| Phase | Name | Status | Verification Evidence |
|---|---|---|---|
| 1.1 | Project foundation | CI VERIFIED | `4210c95`, `docs/TEST_REPORT.md` |
| 1.2 | Resource discovery & rights | CI VERIFIED (Closed) | `464 passed, 4 skipped` pytest, `4` live HTTP passed, `ruff`/`pyright` clean, CI `0500a88` green (`backend`, `flutter`, `docker`); `c91fd3f` docs updated |
| 1.3 | Resource acquisition | CI VERIFIED (`15df850`, PR #3); recovery fixes locally verified | Rights-gated safe downloader (no auto-redirects, per-hop URL policy, size/decompression caps, content sniffing), checksummed storage with quarantine, admin upload/acquire endpoints, migration `0003`; 484 passed / 4 skipped, ruff + pyright strict clean; stale/crashed jobs recovered, refusal audits persisted (mutation-checked) |
| 1.4 | Preprocessing | IN PROGRESS | Extractors (text, Markdown, HTML, PDF, DOCX, CSV/JSON, audio metadata), normalisation, segmentation, incremental processing implemented and tested; OCR and transcription are hooks only (no provider authorised) |
| 1.9 (backend) | Learner accounts and authentication | CI VERIFIED (`b4e4f94`, PR #3) | Register/login/refresh rotation with replay detection/logout/password change/export/delete, lockout, rate limit, profile onboarding fields; migration `0004`; 23 new tests. Flutter screens and e-mail reset not started (no e-mail service) |
| 1.5 (part 1) | Question bank | CI VERIFIED (`207d69a`, PR #3) | Passages, questions, options, answer keys for 8 question types, server-side scoring, four-eyes review (service + DB constraint), rights gate for resource-derived content, AI provenance, versioning; admin API; migration `0005`; 73 new tests. Bank is empty; retrieval not started |
| 1.10 | Exam engine | CI VERIFIED (backend `276fa9f`, app screens `8a30a0f`, progress `d17aa90`; PR #3) | Practice/timed/mock/diagnostic attempts over approved questions only; answer keys hidden until revealed; practice answers locked once checked; server deadlines with auto-submit as of the deadline; idempotent, immutable submission; ownership 404s; export/delete; migration `0006`; 19 new tests. App: sign-in/registration (tokens in memory only), start attempts, answer all question types, practice feedback, submit and results; widget + auth tests. Progress from real submitted results (`/me/progress`, Progress tab). Band estimates and countdown timer not started |
| 1.5 (retrieval), 1.6–1.8, 1.11–1.20 | Retrieval through Release | NOT STARTED | Tracked in `REQUIREMENTS_TRACEABILITY_MATRIX.md` |

## Readiness Dimensions (Current Baseline)

1. **Implementation completeness**: Phase 1.2 complete; Phase 1.3 CI verified; Phase 1.4 in progress; Phase 1.9 backend CI verified; Phase 1.5 question bank CI verified (retrieval not started); Phase 1.10 exam engine (backend, app screens, progress) CI verified; other phases not started.
2. **Local verification completeness**: Python lint/types/tests/integration verified locally (`2026-12-11`). Local Flutter/Docker blocked by environment (no Flutter/Docker installed, Smart App Control ON, 2.7 GB free disk).
3. **CI verification completeness**: `backend`, `flutter`, `docker` green on `0500a88` (PR #2) and on every PR #3 commit through `d17aa90`. `dependency-review` blocked by GitHub repository setting (dependency graph disabled).
4. **Educational content availability**: 120 sources, 337 discovered metadata records, 0 human-approved external resources (by design — requires human legal review).
5. **External integration readiness**: `EXAMPILOT_AI_PROVIDER=none` (no paid AI provider authorized yet).
6. **Release build readiness**: Debug APK, unsigned Windows release, and unsigned iOS builds verified in CI for Phase 1.2; final release artifacts pending Phases 1.3–1.20.
7. **Production deployment readiness**: Not deployed (awaiting full completion & user authorization).
8. **Public store publication**: Not published (requires signing credentials, store accounts, and user authorization).
