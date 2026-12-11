# Phase Acceptance Criteria

1. **Phase 1.2 (Closure)**:
   - Ruff format, Ruff lint, strict Pyright, source registry validation pass with 0 errors.
   - All Python unit + DB tests pass (`EXAMPILOT_REQUIRE_DB_TESTS=1`), live HTTP integration checks pass.
   - `rights_service.py`, `resource_policy.py`, and migration `0002` preservation verified.
   - GitHub Actions (`backend`, `flutter`, `docker`) green on latest Phase 1.2 commit (`0500a88` / `c91fd3f`); external blockers (`dependency-review` repo setting, human approvals, native Bangla review) documented.
2. **Phase 1.3 (Acquisition)**:
   - Only resources with `download_status` in `{allowed, conditional}` (and `storage_status` when persisting) can be acquired; unknown rights are blocked and audited.
   - SSRF protection (pinned DNS, redirect re-validation), file magic/type verification, size limits, SHA-256 checksums, duplicate detection, quarantine for invalid files, retry/backoff, and cancellation all tested.
3. **Phase 1.4 (Preprocessing)**:
   - Deterministic extraction for PDF, HTML, TXT/MD, CSV/JSON, DOCX, and audio metadata; EN/BN Unicode normalization; segmentation into passages/questions/answers with page/section provenance.
   - Incremental processing skips unchanged checksums; malformed/scanned/Bangla/missing-metadata fixtures pass; zero fabricated answers or page numbers.
4. **Phase 1.5 (Knowledge Base)**:
   - Schema expanded cleanly via Alembic migration (reversible down/up + `alembic check` clean + data preservation).
   - Keyword + vector/semantic retrieval respects rights (`is_public_question_bank_eligible` / approved + allowed) and excludes unapproved/restricted records.
5. **Phase 1.6 (AI Question Generation)**:
   - Supports all required question types; grounded generation with structured Pydantic validation, duplicate checks, math verification, quality scoring, and deterministic dev fallback when `EXAMPILOT_AI_PROVIDER=none`.
   - Generated items enter `pending_review` / `draft` and are clearly labeled AI-generated; never auto-published as official items.
6. **Phase 1.7, 1.9–1.18 (Backend Services & APIs)**:
   - Secure auth (`scrypt` + HMAC-signed tokens + RBAC + ownership checks), profile/onboarding/export/delete, universal exam engine, IELTS R/L/W/S, BD admission prep, RAG AI tutor with prompt-injection & active-exam guards, adaptive study plans, analytics, and admin workflows.
   - Every endpoint covered by positive, negative authorization, IDOR, and validation tests.
7. **Phase 1.8 (Flutter App)**:
   - All required screens implemented and wired to real backend endpoints (plus honest offline/unavailable capability states where external services are off).
   - Zero placeholder scores or dead buttons; `flutter analyze`, `dart format`, and all widget/navigation/l10n tests pass in CI.
8. **Phase 1.19–1.20 (Verification, Security, Deployment)**:
   - All 25 E2E user/admin workflows tested against real PostgreSQL; security audit and benchmarks documented; backup/restore script verified; Docker, Android, Windows, and iOS CI builds green.
