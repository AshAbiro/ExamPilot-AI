# Exam engine (Phase 1.10, backend)

The exam engine lets a signed-in learner take a set of approved questions from
the [question bank](QUESTION_BANK.md). The server scores every answer, and the
learner never receives an answer key before they are allowed to see it.

Code: `backend/app/models/attempt.py`, `backend/app/services/exam_engine.py`,
`backend/app/api/v1/attempts.py`. Migration: `0006`.

## Modes

| Mode | Timer | When answers are revealed |
|---|---|---|
| `practice` | none | Each answer is checked as soon as it is given, then locked |
| `timed` | required, 1–300 minutes | After submission |
| `mock` | required, 1–300 minutes | After submission |
| `diagnostic` | none | After submission |

Locking practice answers stops a learner from finding the key by trying every
option. `mock` currently behaves like `timed`. Full-length, section-by-section
mock tests come with the IELTS modules (Phases 1.11–1.14).

## Rules

- **Approved questions only.** Questions are picked at random from the
  approved bank, filtered by exam, subject and section. If fewer match than
  requested, the attempt uses what is available and reports the real count. If
  none match, the request fails with `409`. The bank starts empty, and the
  engine never invents questions.
- **Fixed questions.** An attempt stores the ids of the question versions it
  showed. Approved questions are never edited in place, so later revisions do
  not change attempts already started.
- **Hidden answer keys.** Responses include a `feedback` block (score, answer
  key and explanation) only once the item is revealed. Until then the block is
  `null`, and no answer key or explanation appears anywhere in the response.
- **Deadlines are enforced by the server.** An answer sent after the deadline
  is refused with `409 attempt_expired`. An overdue attempt is submitted
  automatically, as of its deadline, the next time it is opened, listed,
  answered or submitted. Answers saved in time still count.
- **Submitting is final and safe to retry.** A second submit returns the same
  result. Nothing in a submitted attempt can change, and any later answer gets
  `409 attempt_submitted`.
- **Learners see only their own attempts.** Anyone else's attempt returns
  `404`, so an id reveals nothing.
- **Limits:** at most 20 unfinished attempts per learner, 200 questions per
  attempt, and 4,000 bytes per answer.
- **Scores are practice scores.** Each result carries `score_notice`: "Practice
  score on ExamPilot questions. It is not an official exam score or band." No
  band estimate is calculated yet.

Unanswered and malformed answers score zero. Partial credit applies only to
matching questions. See [answer keys and scoring](QUESTION_BANK.md#answer-keys-and-scoring).

## API (bearer access token from `/api/v1/auth/login`)

| Method and path | Purpose |
|---|---|
| `POST /api/v1/attempts` | Start: `{"mode", "question_count", "exam_slug"?, "subject_slug"?, "section_slug"?, "question_type"?, "duration_minutes"?, "review_only"?}` |
| `GET /api/v1/attempts` | The learner's attempts, newest first (paged) |
| `GET /api/v1/attempts/{id}` | One attempt with passages, items and any revealed feedback |
| `PUT /api/v1/attempts/{id}/items/{position}` | Save an answer: `{"response": ...}`; `null` clears it |
| `POST /api/v1/attempts/{id}/submit` | Submit and score |

Answer shapes: a list of option keys for choice questions; `"true"`, `"false"`,
`"not_given"` (or `"yes"`, `"no"`, `"not_given"`); a string for short answers;
an object of item to option key for matching; and a number or numeric string
for numeric questions.

## App (Flutter)

The Practice tab asks the learner to sign in. Once signed in, they choose a
mode, the number of questions and, for timed and mock attempts, a time limit.
They can then answer each question type: chips for choice and true/false
questions, a text field for short and numeric answers, and dropdowns for
matching.

- Practice mode has a "Check answer" button. Other modes have "Save answer".
- Timed and mock attempts show a countdown and the time the attempt ends.
  The countdown uses the device clock; the server enforces the real
  deadline. At zero, the app reloads the attempt, and the server submits it
  as of the deadline and shows the result.
- Submitting asks for confirmation, then shows the server's score with the
  practice-score notice, plus each answer key and explanation.
- AI-generated questions and passages are labelled as such.
- When an access token expires, the app refreshes it once and retries. If
  several requests fail at the same time, they share one refresh, because
  reusing a refresh token makes the server end every session.

Code: `apps/student_app/lib/features/account/*`,
`apps/student_app/lib/features/practice/*`.

## Progress

`GET /api/v1/me/progress` reports the learner's own results from submitted
attempts only:
- the number of submitted and unfinished attempts, and of answered questions;
- accuracy, as points earned divided by points available;
- accuracy by question type and by subject;
- the 10 most recent results.

When nothing has been submitted, the accuracy fields are `null` and the
lists are empty. The app's Progress tab shows these figures, and shows an
empty state until there is a real result.

## Study plan

`GET /api/v1/me/study-plan?utc_offset_minutes=360` builds a plan from the
learner's submitted attempts only. Nothing in it is estimated. The response
includes the rules it used (`rules`), so the app can explain each suggestion.

- **Mistake review.** A question enters review when the learner scores less
  than full marks on it. An unanswered question in a submitted attempt
  counts as a miss. The question is due straight away. After each full-marks
  answer, the next review is 1 day later, then 3 days later. Three full-marks
  answers in a row take it out of review, and any miss puts it back to the
  start. Retired or replaced questions leave the review.
- **Review attempts.** `POST /api/v1/attempts` with `"review_only": true`
  serves only the questions that are due, most overdue first. If none are
  due, the server returns 409 with code `nothing_to_review`.
- **Weak areas.** A question type or subject is flagged when it has at least
  5 scored questions and accuracy below 60%. Each flagged area becomes a
  suggestion to practise it, using the `question_type` or `subject_slug`
  filter.
- **Streak and today.** The streak counts consecutive days, in the
  learner's local time (from the offset the app sends), that have at least
  one answered question in a submitted attempt. It ends today, or yesterday
  if nothing has been answered yet today.
- **Days to exam.** Counted from the target exam date in the learner's
  profile, if one is set.
- **New learners.** A learner with no submitted attempts is offered a
  diagnostic.

These thresholds are ExamPilot's own scheduling choices. They are not a
claim about any exam or any official method. The app shows the plan at the
top of the Progress tab, and each suggestion has a Start button that starts
a real attempt.

Code: `backend/app/services/study_plan_service.py`,
`apps/student_app/lib/features/progress/*`.

## Privacy

Attempts are included in `GET /api/v1/me/export` and are deleted with the
account.

## Not done yet

- Band estimates. These need validated conversion tables from official
  sources, and must be labelled as estimates.
- Section structure, audio playback rules and per-section timing for IELTS
  (Phases 1.11–1.14).
- Staff analytics (Phase 1.18).
