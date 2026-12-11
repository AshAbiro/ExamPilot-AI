# Architecture & Engineering Decision Log

| Date | ID | Decision | Rationale |
|---|---|---|---|
| 2026-12-10 | DEC-001 | Modular monolith (`backend/app`) + separate `ai_engine` and `data_pipeline` packages | Keeps deployment simple while isolating AI gateway and data safety boundaries. |
| 2026-12-10 | DEC-002 | PostgreSQL VARCHAR + CHECK constraints for enums instead of native PG enums | Simpler reversible Alembic migrations; API validates enums strictly. |
| 2026-12-10 | DEC-003 | Deny-by-default rights + DB CHECK `approved_requires_verified_rights` + four-eyes evidence verification | Prevents accidental publication or scraping of copyrighted material even if code paths fail. |
| 2026-12-11 | DEC-004 | Pure-Python `scrypt` password hashing and HMAC-SHA256 signed JWT/session tokens using stdlib (`hashlib`, `hmac`, `secrets`) | Avoids native C-extension DLLs blocked by Windows Smart App Control while maintaining strong cryptographic security. |
| 2026-12-11 | DEC-005 | Stacked feature branch `feature/complete-exampilot` branched from `feature/phase-1.2-resource-discovery` | Preserves unmerged PR #2 cleanly without touching protected `main`, while triggering full CI on PRs. |
| 2026-12-11 | DEC-006 | Deterministic offline AI development provider (`local_dev`) distinct from `mock` (tests-only) and `none` (AI disabled) | Satisfies Phase 1.6/1.13/1.14/1.16 local/offline functionality without paid API calls or pretending local heuristics equal production LLM quality. |
