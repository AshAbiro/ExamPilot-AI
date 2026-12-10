# Resource discovery test report (2026-12-11)

| Check | Result |
|---|---|
| ruff format / ruff lint / pyright strict (`scripts/lint.ps1`) | PASS (0 errors) |
| Source registry validation | PASS (120 sources, schema v2) |
| Python tests (`pytest`, local PostgreSQL 17) | PASS: 464 passed, 4 skipped (live-API tests need `-Integration`) |
| data_pipeline tests (HTTP safety, parsers, engine, classification) | 214 passed |
| Backend DB tests: discovery service, rights, scheduler, admin API, sources API, CLI, migrations, enum consistency | included above |
| Migration 0001→0002 data preservation | PASS (test_0002_preserves_existing_rows) |
| Dev DB migrated to 0002 (backup taken first) | done; 4 seed resources preserved |
| `flutter analyze` | PASS (no issues) |
| Flutter widget tests (5 new) | **BLOCKED locally** (Smart App Control blocks `impellerc.exe`); run in CI only |
| Benchmark | measured, see RESOURCE_CLASSIFICATION.md |
| CI on GitHub | **NOT RUN** (nothing pushed) |

## Live bounded discovery (2026-12-11, ≤20 pages per source, metadata only)
| Source | Result |
|---|---|
| ielts-official (sitemaps) | succeeded: 201 items (198 new) |
| cambridge-english (sitemap) | succeeded: 126 items |
| bracu-admissions-sample-questions, openslr-101/12/60 (direct URL) | succeeded: 1 item each |
| nctb-qa-huggingface (HF API) | succeeded: 1 item |
| bracu (sitemap) | failed: HTTP 403 to the bot (robots allowed); not bypassed |
| nsu-admissions | blocked: robots.txt disallows (expected) |
| 5 GitHub repositories | failed: GitHub unauthenticated quota exhausted (403, remaining 0); no token used |

Database after the run: 120 registered sources, 14 with configuration, 0 enabled, 7 successfully
checked, 7 failing; 332 resource records (4 seed + 328 discovered), all `discovered`;
0 publicly visible; 0 approved; 2 possible duplicates flagged (not merged).
