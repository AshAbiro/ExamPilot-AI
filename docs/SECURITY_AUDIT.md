# Security review (Phase 1.19, in progress)

Last reviewed: 2026-12-11, against branch `feature/complete-exampilot`.

This review was done by the development agent working in the repository.
It is not an independent audit or a penetration test; one is still needed
before launch. Each control below names the tests that check it, so the
claims can be verified by running the suite.

## Controls and their evidence

| Area | Control | Evidence |
|---|---|---|
| Passwords | scrypt hashes; minimum strength; generic login errors; lockout after repeated failures | `test_api_account.py` |
| Sessions | 15-minute access tokens; refresh tokens rotate on every use, and replaying one signs the account out everywhere; logout and logout-all | `test_api_account.py`; app: `auth_controller_test.dart` (one shared refresh) |
| Account state | Every request re-checks the account, so disabling a learner ends access at once, including tokens already issued | `test_staff_admin.py::test_disabling_a_learner_ends_access_at_once` |
| Ownership (IDOR) | `/me` routes have no user ids. Another learner's attempt or writing response returns 404 | `test_exam_engine.py`, `test_writing.py::test_responses_are_private`, `test_study_plan.py` |
| Answer keys | Hidden until submission, or until a practice answer is checked and locked; scoring is server-side only | `test_exam_engine.py` (ownership and deadline checks mutation-tested) |
| Deadlines | Enforced by the server, with automatic submission as of the deadline | `test_exam_engine.py` |
| Content integrity | Four-eyes approval enforced by the service and by database checks; rights gate for resource-derived content; AI provenance recorded | `test_question_bank.py`, `test_writing.py` |
| Rights | Nothing is approved without verified rights (`approved_requires_verified_rights`); downloads are rights-gated with SSRF and redirect protection | `test_rights_service.py`, acquisition tests |
| Admin API | Off by default; loopback-only by default; role-ranked tokens; learner personal data needs the admin role; reviewers never see learner identities | `test_api_admin.py`, `test_staff_admin.py`, `test_writing.py` |
| Audit | Staff decisions on learners and content are written to an append-only table (a database trigger refuses updates and deletes) | `test_staff_admin.py::test_audit_trail_is_append_only` |
| Input limits | Answer size cap (4,000 bytes); writing response cap (20,000 characters); paging caps; the search treats `%` and `_` literally | `test_exam_engine.py`, `test_writing.py`, `test_staff_admin.py` |
| Rate limits | Sign-in and registration limited per client address | `test_api_account.py` |
| Privacy | Export includes attempts and writing; deleting the account cascades to both | `test_exam_engine.py`, `test_writing.py` |
| Database roles | Migrations run as the owner role; the API runs as an app role with data rights only; the database port is not published | `infrastructure/docker/postgres/init/10-roles.sh`, `scripts/localdb.py`; the docker CI job checks the port is not published and the API is not root |
| Dependencies | `pip-audit` on the locked requirements in CI; Dependabot for uv, pub, GitHub Actions and Docker | `.github/workflows/backend.yml` |
| Backups | Checksummed dumps; restore only into a new database; a drill compares every table's row count | `infrastructure/scripts/*`; docker CI job |
| Honesty | Practice scores and reviewer bands carry notices that they are not official; no placeholder data in the app | `SCORE_NOTICE`, `FEEDBACK_NOTICE`; widget tests |

## Findings fixed during this review

1. **Cleared answers counted as answered.** Clearing an answer stored JSON
   `null`, which SQL `IS NOT NULL` counted, so progress, streaks and
   analytics overstated activity. The column now stores SQL NULL, and a
   regression test covers it
   (`test_staff_admin.py::test_question_statistics_flag_hard_questions`).
2. **Local dates in the wrong time zone.** The database returned times in
   its session time zone, which shifted learners' local dates. Times are
   now converted to UTC before the learner's offset is applied
   (`test_study_plan.py::test_streak_counts_local_days_with_answers`).

## Known risks and open items

- **Rate limiting is per process and in memory.** With several API
  processes, the effective limit multiplies. A shared limiter (for example
  Redis) or a limit at the proxy is needed before scaling out.
- **Only sign-in and registration are rate-limited.** Other learner
  endpoints rely on authentication and per-user caps (20 open attempts,
  20 drafts). A general per-user request limit is recommended.
- **No TLS in the local stack.** The API listens on 127.0.0.1. Production
  needs TLS termination at a proxy, which belongs to hosting (Phase 1.20,
  not authorised yet).
- **Copied exports.** "Copy my data" places personal data on the clipboard,
  where other apps can read it on some platforms. A file download should
  replace it once a file-saving plugin is approved.
- **Sign-in does not survive restarts.** Tokens are kept in memory only.
  Persisting them needs platform secure storage; storing them in plain
  preferences would be a security regression.
- **No password reset.** No e-mail service is authorised.
- **Admin API exposure.** If `admin_api_local_only` is turned off, the
  admin API must sit behind a VPN or an authenticating proxy. Admin tokens
  are bearer secrets and should be rotated.
- **Independent review.** A third-party penetration test, and a privacy
  review for Bangladesh's data-protection rules, are still to be done.
