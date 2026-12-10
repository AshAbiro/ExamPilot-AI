# Phase 1.2 verification

| Acceptance criterion | Status |
|---|---|
| Phase 1.1 readiness reviewed; Phase 1.1 tests passing | PASS (two Phase 1.1 test files updated for the documented visibility tightening and the larger registry) |
| Existing data preserved | PASS (pg_dump backup, migration preservation test, seed records intact) |
| Extensible registry; Dhaka sources registered | PASS (120; BRACU, NSU, DU, BUET… plus IELTS bodies) |
| Adapter architecture; multiple methods functional | PASS (unit tests; live: sitemap, direct URL, HF API) |
| URL normalisation; network restrictions | PASS (tests) |
| Classification; duplicate detection | PASS |
| Rights defaults; review workflow | PASS |
| History; scheduling foundation; change detection | PASS |
| Migrations | PASS (tests + dev DB) |
| API endpoints; admin protected | PASS (tests) |
| Flutter explorer functional | PARTIAL: implemented, analyzer clean; widget tests BLOCKED locally, not yet run in CI |
| Export; CLI | PASS (tests, live use) |
| Security review | DONE (RESOURCE_SECURITY.md) |
| Live discovery where permitted | DONE with real failures recorded (BRACU 403, GitHub quota) |
| CI green | NOT RUN (not pushed) |

Defects found and fixed during verification: sitemap cap applied before filters; robots swallowed
cancellation; validation failures not audited; zero-item failed runs reported as partial success;
GitHub quota reported as generic error; SQLAlchemy 2.1 deprecation; slow classifier (2.6× faster,
equivalence-tested on 336k comparisons); weak display-filter test strengthened (mutation-checked).
