# ExamPilot AI — Master Project Plan

Last updated: 2026-12-11
Branch: `feature/complete-exampilot` (branched from `feature/phase-1.2-resource-discovery` @ `c91fd3f`)

## 1. Objective & Scope Reconciled

This plan reconciles the repository's authoritative roadmap (`docs/ROADMAP.md`) with the full autonomous project completion directive (Phases 1.1–1.20). All established architectural decisions, licensing constraints (`AGENTS.md`), and security invariants are preserved:

- **Backend**: Python 3.12, FastAPI modular monolith (`backend/app`), SQLAlchemy 2.1, Alembic, PostgreSQL 17, `ai_engine`, `data_pipeline`.
- **Frontend**: Flutter (stable >= 3.47.0) in `apps/student_app` (Android, iOS, Windows), Riverpod 3, GoRouter, Dio, English & Bangla localization.
- **Safety & Integrity Rules**:
  - Deny-by-default rights (`unknown` = not allowed). Nothing becomes `approved` without verified evidence and DB constraint `approved_requires_verified_rights`.
  - No scraping or bypassing `robots.txt`, paywalls, auth, or rate limits.
  - No paid API calls without explicit authorization (`EXAMPILOT_AI_PROVIDER=none` by default; deterministic local/offline mode and provider adapters ready for authorized activation).
  - Never present AI feedback as official IELTS/university scores or generated items as official past papers.
  - No fake UI or placeholder numbers.

## 2. Work Streams & Execution Order

| Stream | Directive Phases | Roadmap Alignment | Core Deliverables |
|---|---|---|---|
| **S1 — Phase 1.2 Closure** | 1.2 | 1.2 | Verified baseline (`464 passed, 4 skipped` pytest, `4` live integration passed, `ruff`, `pyright`, `alembic check`, CI green on `0500a88`), tracking & traceability docs |
| **S2 — Acquisition & Processing** | 1.3, 1.4 | 1.3 | Rights-gated acquisition engine (SSRF/redirect/size/type/checksum/quarantine/retry/history), content extraction & preprocessing (PDF, HTML, TXT/MD, CSV/JSON, DOCX, WAV/MP3 metadata, OCR/transcription hooks, EN/BN normalization, segmentation, quality checks) |
| **S3 — Knowledge Base & AI Gen** | 1.5, 1.6 | 1.3, 1.5 | Expanded PostgreSQL schema (users, profiles, documents, chunks, embeddings, questions, sessions, attempts, writing/speaking, study plans, analytics, audit logs), keyword + vector/semantic retrieval, grounded question generation + deterministic dev mode + review gates |
| **S4 — Auth, Exam Engine & Modules** | 1.7, 1.9–1.18 | 1.4–1.12, 1.16 | User auth (scrypt + HMAC/JWT + RBAC + ownership), universal exam engine, IELTS Reading/Listening/Writing/Speaking, Bangladesh admission prep (verified vs unverified facts preserved), AI tutor (RAG + prompt injection defense + EN/BN/Banglish), adaptive study planning, analytics, admin API |
| **S5 — Flutter Cross-Platform App** | 1.8, cross-cutting | 1.13–1.15 | Complete responsive UI (Splash, Onboarding, Auth, Dashboard, Exams, Resources, Practice, Reading, Listening, Writing, Speaking, Admission, AI Tutor, Study Plan, Analytics, Bookmarks, Notifications, Profile, Settings, Privacy, Help, Admin Reviewer Panel), EN/BN l10n, offline caching |
| **S6 — Verification, Security & Perf** | 1.19 | 1.16–1.17 | Full pytest + integration + E2E workflow tests, negative auth & rights mutation tests, security audit, performance benchmarks |
| **S7 — Deployment & Release** | 1.20 | 1.18–1.20 | Hardened Dockerfile/Compose, backup/restore scripts & drills, GitHub Actions CI/CD (Android/Windows/iOS/Docker/Backend), release artifacts, final documentation & audit |
