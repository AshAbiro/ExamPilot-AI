# Writing practice (Phase 1.13)

Learners write responses to reviewed writing tasks. Human reviewers can
give written feedback. No automatic or AI scoring takes place, because no
AI provider is authorised (`EXAMPILOT_AI_PROVIDER=none`).

## Rules

- **Tasks follow the question bank's rules.** A task starts as pending
  review. It is approved by a reviewer who is not its author, and a database
  check enforces this. Resource-derived tasks need a resource whose rights
  allow use in the question bank. AI-generated tasks must record the model
  and prompt version. Learners see approved tasks only.
- **Task settings are set by authors.** The minimum word count and suggested
  time belong to each task. ExamPilot does not assume any exam's official
  limits.
- **Drafts.** A draft is private to the learner. It can be saved any number
  of times and deleted. Each response is limited to 20,000 characters, and a
  learner can have at most 20 drafts at once.
- **Word count.** The server counts runs of non-space characters, which
  works for English and Bangla.
- **Submission.** Submitting is idempotent, and a submitted response never
  changes. A response with no words cannot be submitted.
- **Feedback.** A reviewer writes feedback once per submitted response: an
  overall comment, optional comments on content, organisation, vocabulary
  and grammar, and an optional estimated band (1–9 in half steps).
  - Learners always see this notice with feedback: "Feedback from an
    ExamPilot reviewer. Any band shown is the reviewer's estimate, not an
    official exam score."
  - The four comment areas are ExamPilot's own headings, not an exam's
    official criteria.
- **Privacy.**
  - Reviewers see the response text, never the learner's name or email.
  - Responses and feedback are included in the account export and deleted
    with the account.
  - Each feedback is recorded in the audit trail.

## API

Learner endpoints (bearer access token):

| Method and path | Purpose |
|---|---|
| `GET /api/v1/writing/tasks?exam_slug=` | Approved tasks |
| `POST /api/v1/writing/submissions` | Start a draft: `{"task_id"}` |
| `GET /api/v1/writing/submissions` | The learner's responses, newest first |
| `GET /api/v1/writing/submissions/{id}` | One response, with any feedback |
| `PUT /api/v1/writing/submissions/{id}` | Save a draft: `{"body"}` |
| `POST /api/v1/writing/submissions/{id}/submit` | Submit |
| `DELETE /api/v1/writing/submissions/{id}` | Delete a draft |

Admin endpoints (the admin API is off by default and accepts local
connections only):

| Method and path | Role | Purpose |
|---|---|---|
| `GET /api/v1/admin/writing/tasks?status=` | viewer | All tasks |
| `POST /api/v1/admin/writing/tasks` | reviewer | Create a task (pending review) |
| `POST /api/v1/admin/writing/tasks/{id}/review` | reviewer | Approve or reject; notes are required to reject |
| `POST /api/v1/admin/writing/tasks/{id}/retire` | reviewer | Retire an approved task |
| `GET /api/v1/admin/writing/submissions?awaiting_feedback=true` | reviewer | Submitted responses, oldest first |
| `POST /api/v1/admin/writing/submissions/{id}/feedback` | reviewer | Give feedback once |

Code: `backend/app/services/writing_service.py`,
`backend/app/api/v1/writing.py`, `backend/app/api/admin/writing.py`,
migration `0008`.

## App

Practice has a "Writing practice" entry, which shows the learner's responses
and the approved tasks. In a task's editor, the learner sees the task's
targets and a live word count (the same rule as the server). They can save a
draft, delete it, or submit it after confirming. A submitted response is
read-only. Its feedback, when given, shows the reviewer's estimated band (if
any), the overall comment, comments under each heading, and the
estimate notice.

Code: `apps/student_app/lib/features/writing/*`.

## Not done yet

- AI feedback. This needs an authorised provider and an evaluation against
  human reviewers before it can be offered.
- Images for tasks that describe a chart or diagram.
