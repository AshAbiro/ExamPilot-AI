# Staff administration (Phase 1.18)

These endpoints are part of the administrative API, which is off by default
and accepts local connections only (see `docs/RESOURCE_API_REFERENCE.md`).
Every request needs an admin API token.

| Method and path | Role | Purpose |
|---|---|---|
| `GET /api/v1/admin/learners?search=&status=` | admin | Learner accounts with their number of submitted attempts. Search matches email or display name; `%` and `_` are matched literally |
| `POST /api/v1/admin/learners/{id}/disable` | admin | Block sign-in and revoke every session. Body: `{"reason": "..."}` (3–500 characters) |
| `POST /api/v1/admin/learners/{id}/enable` | admin | Allow sign-in again and clear any lockout. Body: `{"reason": "..."}` |
| `GET /api/v1/admin/analytics/overview` | viewer | Aggregate counts: learners, attempts, attempts by mode, question bank by status, overall accuracy, and 30 UTC days of registrations, submissions and answers |
| `GET /api/v1/admin/analytics/questions?min_responses=10&limit=50` | reviewer | For each approved question with enough scored responses: the number of responses, the mean score and the share left unanswered, lowest mean first |
| `GET /api/v1/admin/audit?target_type=&target_id=` | admin | The audit trail, newest first |

## Rules

- **Personal data.** Learner emails and names are shown only to the admin
  role. The analytics overview contains no personal data.
- **Disabling takes effect at once.** Every request re-checks the account,
  so tokens that were already issued stop working. Refreshing a token and
  signing in are refused with the code `account_disabled`.
- **Real numbers only.** Analytics are counted from database rows. A day
  with no activity shows zero. Nothing is estimated or sampled.
- **Low mean scores.** A question with a very low mean score may be hard,
  or its answer key may be wrong. A reviewer should check the question
  before acting.
- **Audit trail.** These actions are recorded with the staff token name,
  the time and the details given: disabling and enabling learners, approving
  or rejecting questions and passages, and retiring questions. The
  `admin_audit_events` table is append-only: a database trigger refuses
  updates and deletions.

Code: `backend/app/api/admin/staff.py`,
`backend/app/services/learner_admin_service.py`,
`backend/app/services/analytics_service.py`,
`backend/app/services/audit_service.py`, migration `0007`.

## Not done yet

- A web dashboard for staff. The API is complete, but there is no staff
  user interface yet.
- Resource-rights decisions are recorded in their own history table
  (`permission_changes`), not in this audit trail.
