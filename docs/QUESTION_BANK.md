# Question bank (Phase 1.5, part 1)

The question bank stores practice questions, their answer keys and
explanations, and the reading passages they belong to. Nothing in it reaches
learners until a second person has reviewed it.

Code: `backend/app/models/content.py`, `backend/app/services/question_service.py`,
`backend/app/services/answer_rules.py`, `backend/app/api/admin/content.py`.
Migration: `0005`.

## What is stored

| Table | Holds |
|---|---|
| `passages` | Reading passages: title, body, language, origin, provenance, review state |
| `questions` | Prompt, type, answer key (`answer_spec`), explanation, difficulty 1–5, points, exam/subject/topic, optional passage, origin, provenance, review state, version |
| `question_options` | Choice or matching options: key (`A`–`Z`, digits), text, position |

### Origin and provenance

Every item records where it came from (`origin`):

- `original`: written by the team.
- `licensed_resource`: derived from a resource in the registry. It must name
  that resource (`source_resource_id`), and can only be approved while the
  resource is eligible for the public question bank: approved, licence
  verified, and redistribution and commercial use both `allowed`. Unknown
  rights never qualify. See `services/resource_policy.py`.
- `ai_generated`: must record the model and prompt version, still needs a
  human reviewer, and must be labelled as AI-generated wherever it is shown.

ExamPilot questions are practice material. They are not official exam
questions, and they must never be presented as official.

## Review workflow

```
draft ──submit──▶ pending_review ──approve──▶ approved ──retire──▶ retired
  ▲                    │
  └──── edit ◀── rejected (needs a reason)
```

- Only `draft` and `rejected` items can be edited. Editing makes the editor
  the author, so they cannot approve their own change.
- **Four-eyes rule**: the reviewer must not be the author. This is enforced
  in the service and by the database (`approved_requires_independent_review`).
- Approval also needs an explanation (`approved_requires_explanation`), a
  valid answer key, eligible rights for resource-derived content, and an
  approved passage when the question has one.
- **Versions**: an approved question is changed with *revise*. That creates
  a new draft version that supersedes it. The old version stays approved and
  in use until the new one is approved, then it is retired. Each version has
  at most one successor.

## Answer keys and scoring

`answer_spec` is validated when the question is saved:

| Type | Answer key | Scoring |
|---|---|---|
| `multiple_choice` | `{"correct": ["B"]}` | exact |
| `multiple_select` | `{"correct": ["A", "C"]}` | all or nothing |
| `true_false_not_given` | `{"correct": "not_given"}` | exact |
| `yes_no_not_given` | `{"correct": "yes"}` | exact |
| `short_answer`, `sentence_completion` | `{"accepted": ["urban trees"], "max_words": 3}` | ignores case, spacing and punctuation; over the word limit scores zero |
| `matching` | `{"pairs": {"1": "C", "2": "A"}}` | partial credit per item |
| `numeric` | `{"value": "12.5", "tolerance": "0.05"}` | absolute tolerance |

Scoring (`score_response`) always runs on the server. Malformed responses
score zero; they never cause an error. Answer keys are only returned by the
administrative API; learner-facing endpoints (Phase 1.10) must not return them
before an answer is submitted.

## Administrative API

The administrative API is off by default, accepts local connections only, and
needs a bearer token (see `docs/RESOURCE_API_REFERENCE.md`). Writing and reviewing
need the `reviewer` role; reading needs `viewer`.

| Method and path | Purpose |
|---|---|
| `GET /api/v1/admin/questions` | List; filter by `status`, `origin`, `exam`, `passage_id`; search with `q` |
| `GET /api/v1/admin/questions/{id}` | One question with options and answer key |
| `POST /api/v1/admin/questions` | Create a draft |
| `PUT /api/v1/admin/questions/{id}` | Edit a draft or rejected question |
| `POST /api/v1/admin/questions/{id}/submit` | Send for review |
| `POST /api/v1/admin/questions/{id}/review` | `{"approve": true\|false, "notes": "..."}` |
| `POST /api/v1/admin/questions/{id}/revise` | New draft version of an approved question |
| `POST /api/v1/admin/questions/{id}/retire` | Withdraw an approved question |
| `GET /api/v1/admin/passages`, `GET /api/v1/admin/passages/{id}` | List (search with `q`) and read passages |
| `POST /api/v1/admin/passages` | Create a passage (starts in `pending_review`) |
| `POST /api/v1/admin/passages/{id}/review` | Approve or reject a passage |

### Search

`q` is a full-text search: over the prompt and explanation for questions,
and over the title and body for passages. It uses web-search syntax:
`"quoted phrase"`, `or`, and `-word` to exclude a word. Results are ranked by
relevance, then newest first. The text configuration is PostgreSQL's
language-neutral `simple`: words are split on spaces and punctuation and are
not stemmed, so English and Bangla are matched the same way, but `trees` does
not match `tree`. The search text is passed to the database as a parameter,
never as SQL, and is at most 200 characters. There is no index yet: a scan is
fast at the bank's current size. Add a GIN expression index if it grows to
hundreds of thousands of rows. Tests: `test_staff_search_*` in
`backend/tests/test_question_bank.py`.

## Not done yet

- The bank is empty. No questions are bundled, and none will be copied from
  unlicensed sources.
- AI question generation (Phase 1.6) needs an authorised AI provider and
  budget.
- Semantic (embedding) retrieval and retrieval over processed resource
  documents: both need an authorised embedding provider. Staff keyword
  search is done (above).

## AI-drafted questions (Phase 1.6)

`POST /api/v1/admin/generation/questions` (reviewer role) asks the
configured AI provider for a batch of draft questions. Body:
`{"question_type", "count" (1–10), "exam_slug"?, "subject_slug"?,
"topic_hint"?, "difficulty"?, "passage_id"?}`.

- **Off by default.** With `EXAMPILOT_AI_PROVIDER=none`, the endpoint returns
  503 with code `ai_unavailable`. Provider errors return 503 with code
  `ai_failed`. No output is ever invented.
- **Validation.** Each draft is checked exactly like an authored question:
  answer-key shape, options, exam and subject. Invalid drafts are dropped,
  and the response gives the reason for each one.
- **De-duplication.** A draft whose prompt matches an existing question
  (ignoring case and spacing) is dropped.
- **Review gate.** Accepted drafts are stored as `ai_generated`, with the
  provider, model and prompt version (`question-drafts-v1`), and go straight
  to `pending_review`. The staff member who asked for them is recorded as
  the author, so a different reviewer must approve each one.
- **Grounding.** With `passage_id`, the passage must already be approved,
  and the model is told to use only that text. Reviewers still check every
  question.
- **Audit and usage.** Every batch is recorded in the audit trail, and the
  response reports token usage.

Code: `backend/app/services/generation_service.py`,
`backend/app/api/admin/generation.py`; tests: `test_generation.py`. They
use the deterministic mock provider; no paid calls are made.
