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
| 1.10 | Exam engine | CI VERIFIED (backend `276fa9f`, app screens `8a30a0f`, progress `d17aa90`; PR #3) | Practice/timed/mock/diagnostic attempts over approved questions only; answer keys hidden until revealed; practice answers locked once checked; server deadlines with auto-submit as of the deadline; idempotent, immutable submission; ownership 404s; export/delete; migration `0006`; 19 new tests. App: sign-in/registration (tokens in memory only), start attempts, answer all question types, practice feedback, submit and results; widget + auth tests. Progress from real submitted results (`/me/progress`, Progress tab). Band estimates not started; countdown added later |
| 1.17 | Study plan | CI VERIFIED (`d5d5aff`: backend, flutter, docker green) | `/me/study-plan`: review intervals 0/1/3 days, weak areas from real results, review-only attempts; Progress tab section; 8 tests. See `EXAM_ENGINE.md` |
| 1.18 | Staff administration | Backend CI VERIFIED (`89ecd09`) | Learner list, disable/enable with reason (sessions revoked), analytics overview and per-question stats, append-only audit trail (DB trigger), content decisions audited; migration `0007`; 8 tests. No staff app screens (API only). See `STAFF_ADMIN.md` |
| 1.13 | Writing practice | Backend CI VERIFIED (`89ecd09`); app screens CI-tested, see readiness item 3 | Reviewed tasks, private drafts, immutable submissions, anonymous human feedback with optional estimated band (labelled unofficial); migration `0008`; 9 tests; app list/editor screens with widget test. No AI writing feedback (no provider) |
| 1.6 | AI-drafted questions | Backend CI VERIFIED (`44fa156`) | Gateway call returns validated, de-duplicated drafts that always go to independent review; `ai_unavailable` while provider is `none`; 5 tests. See `QUESTION_BANK.md` |
| 1.16 | AI tutor | Backend CI VERIFIED (`10044ec`: backend, docker green); app hook pending CI | Explanations only for revealed answers, grounded prompt, daily limit, usage-only records (migration `0009`), `ai_unavailable` while provider is `none`; 6 tests. App: tutor tab shows status and usage; "Explain" button on revealed answers only when the server reports the tutor available; widget tests. See `AI_TUTOR.md` |
| 1.19 / 1.20 | Security review, operations | IN PROGRESS | `SECURITY_AUDIT.md` (control-to-test table, 2 findings fixed); backup/restore scripts with a restore drill run in CI (`4670e93`: 37 tables, alembic `0008`). Independent penetration test not done |
| 1.10 (additions) | Countdown, account screen | App changes | Attempt countdown widget; account screen (goals, password, export, sign out everywhere, delete) |
| 1.5 (retrieval), 1.7, 1.8, 1.11, 1.12, 1.14, 1.15 | Retrieval, Listening, Speaking, admission formats, release | NOT STARTED or BLOCKED | Blocked items need owner decisions: AI provider and budget, audio plugins and licensed audio, verified admission sources, signing and hosting. Tracked in `REQUIREMENTS_TRACEABILITY_MATRIX.md` |

## Readiness Dimensions (Current Baseline)

1. **Implementation completeness**: Phases 1.1–1.3 complete; 1.4 in progress; 1.9 backend, 1.5 question bank, 1.10 exam engine, 1.17 study plan, 1.18 staff API and 1.13 writing (human feedback) implemented; 1.6 question drafting and 1.16 tutor implemented but off until an AI provider is authorised; Listening, Speaking, admission formats, retrieval and release not started.
2. **Local verification completeness**: Python suite 638 passed / 4 skipped (live-API tests need `EXAMPILOT_LIVE_API_URL`), ruff and pyright strict clean, migrations `0007`–`0009` round-tripped (`2026-12-11`). Flutter cannot run locally (Smart App Control); only `dart format` runs locally, and app changes are verified in CI.
3. **CI verification completeness**: `backend` and `docker` green on every PR #3 commit through `10044ec`, including the backup/restore drill. `flutter` last fully green on `d5d5aff`. Later runs failed first on lint (`unawaited_futures`), then on a missing import, then on a real bug: the delete-account dialog disposed its text controller while the dialog was still closing. All three are fixed; the dialog fix is in the commit after `10044ec`, and its CI result is recorded in the PR. `dependency-review` blocked by a GitHub repository setting (dependency graph disabled).
4. **Educational content availability**: 120 sources, 337 discovered metadata records, 0 human-approved external resources (by design — requires human legal review).
5. **External integration readiness**: `EXAMPILOT_AI_PROVIDER=none` (no paid AI provider authorized yet).
6. **Release build readiness**: Debug APK, unsigned Windows release, and unsigned iOS builds verified in CI for Phase 1.2; final release artifacts pending Phases 1.3–1.20.
7. **Production deployment readiness**: Not deployed (awaiting full completion & user authorization).
8. **Public store publication**: Not published (requires signing credentials, store accounts, and user authorization).
