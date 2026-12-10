# Phase 1.2 verification

| Acceptance criterion | Status |
|---|---|
| Phase 1.1 readiness reviewed; Phase 1.1 tests passing | PASS (two Phase 1.1 test files updated for the documented visibility tightening and the larger registry) |
| Existing data preserved | PASS (pg_dump backup, migration preservation test, seed records intact) |
| Extensible registry; Dhaka sources registered | PASS (120; BRACU, NSU, DU, BUET… plus IELTS bodies) |
| Adapter architecture; multiple methods functional | PASS (unit tests; live: sitemap, direct URL, Hugging Face API, GitHub API) |
| URL normalisation; network restrictions | PASS (tests) |
| Classification; duplicate detection | PASS |
| Rights defaults; review workflow | PASS |
| History; scheduling foundation; change detection | PASS |
| Migrations | PASS (tests + dev DB) |
| API endpoints; admin protected | PASS (tests) |
| Flutter explorer functional | PASS in CI (49 Flutter tests incl. 5 resource-explorer tests; Android, Windows, iOS unsigned builds). Not runnable locally (Smart App Control) |
| Export; CLI | PASS (tests, live use) |
| Security review | DONE (RESOURCE_SECURITY.md) |
| Live discovery where permitted | DONE: 12 of 14 configured sources succeeded; BRACU sitemap 403 and NSU robots.txt block kept as recorded failures. GitHub sources succeeded on retry after the quota reset; a repeat run created nothing |
| CI green | PASS for backend, flutter, docker on `0500a88` ([PR #2](https://github.com/AshAbiro/ExamPilot-AI/pull/2)). dependency-review FAILS: repository dependency graph disabled (setting, not code) |

## CI evidence (2026-12-11)

| Commit | Workflow | Result |
|---|---|---|
| `84b286a` (implementation) | backend | FAILED: live API test expected a public seed resource (stale under the new visibility policy) |
| `84b286a` | flutter | FAILED: widget test tapped an off-screen filter chip |
| `84b286a` | docker | success |
| `0500a88` (test fixes) | backend ([run](https://github.com/AshAbiro/ExamPilot-AI/actions/runs/48667362154)) | success: ruff, pyright strict, registry validation, 464 passed / 4 skipped, live API 4 passed, CLI smoke, benchmark, pip-audit |
| `0500a88` | flutter ([run](https://github.com/AshAbiro/ExamPilot-AI/actions/runs/48667362149)) | success: analyze, 49 tests, Android debug APK, Windows release, iOS no-codesign |
| `0500a88` | docker ([run](https://github.com/AshAbiro/ExamPilot-AI/actions/runs/48667362253)) | success: compose stack smoke test |
| both | dependency-review | failure: `Forbidden` from the dependency-graph API (dependency graph disabled) |

No test was disabled or weakened; the backend fix asserts the stricter policy (public list empty).

Defects found and fixed during verification: sitemap cap applied before filters; robots swallowed
cancellation; validation failures not audited; zero-item failed runs reported as partial success;
GitHub quota reported as generic error; SQLAlchemy 2.1 deprecation; slow classifier (2.6× faster,
equivalence-tested on 336k comparisons); weak display-filter test strengthened (mutation-checked); two test assumptions found by CI.

Verdict: **READY WITH DOCUMENTED EXTERNAL LIMITATIONS** (dependency graph setting, BRACU 403,
NSU robots.txt, unauthenticated GitHub quota, no human-approved resources yet). PR #2 is not merged.
