# AI tutor (Phase 1.16)

The tutor explains a practice question **after** its answer is final. It is
study help written by an AI model: it is not official exam material, and it
does not give scores.

## Status

- Backend: implemented (`backend/app/services/tutor_service.py`,
  `backend/app/api/v1/tutor.py`, tests in `backend/tests/test_tutor.py`).
- Off by default. With `EXAMPILOT_AI_PROVIDER=none`, `GET /api/v1/tutor/status`
  reports `available: false` and explain requests return
  `503 ai_unavailable`. No text is ever invented.
- No real provider is connected. Turning one on needs the owner's approval
  of a provider and a budget (AGENTS.md rule 4).
- App: the AI Tutor tab shows whether the tutor is on and today's usage. An
  "Explain with AI tutor" button appears under a revealed answer only when
  the status endpoint reports `available: true`. It opens a sheet with an
  optional question (at most 500 characters) and shows the answer with the
  server's notice. Tests: `apps/student_app/test/widget/tutor_flow_test.dart`.

## Endpoints (signed-in learner)

| Method | Path | Result |
|---|---|---|
| GET | `/api/v1/tutor/status` | `{available, daily_limit, used_today}` |
| POST | `/api/v1/tutor/attempts/{attempt_id}/items/{position}/explain` | `{text, provider, model, notice, daily_limit, used_today}` |

The POST body is `{"question": "..."}` (optional, at most 500 characters).

## Rules and how they are enforced

| Rule | Enforcement | Test |
|---|---|---|
| Never during an exam or before the answer is final | Uses the exam engine's own reveal rule (`is_revealed`): the attempt is submitted, or the practice-mode item is locked. Otherwise `409 not_revealed`. | `test_the_tutor_never_explains_an_answer_that_is_not_final` |
| Only the learner's own attempts | Attempt is looked up by id **and** owner; otherwise `404`. | `test_tutor_requests_are_private_and_validated` |
| Grounded | The prompt holds only the question, options, the learner's answer, the answer key, the reviewed explanation and the passage (truncated to 6,000 characters). The model is told to use only that material and to say when it is not enough. | `test_prompt_is_grounded_and_treats_the_learner_question_as_data` |
| Prompt injection | The learner's question is wrapped in `<learner_question>` tags, and the system prompt says to treat it as data. This lowers the risk but does not remove it. The answer is already visible to the learner, so the tutor has no secret to leak. | same |
| Cost control | Daily limit per learner per UTC day (`EXAMPILOT_TUTOR_DAILY_LIMIT`, default 20; `429 tutor_limit` when reached). The learner's row is locked while the limit is checked, so parallel requests cannot go over it. Failed calls cost no quota. | `test_explanations_are_labelled_recorded_without_text_and_limited`, `test_provider_failures_cost_no_quota` |
| Privacy | Only usage is stored (`tutor_requests`: time, item, provider, model, token counts). Questions and answers are not stored. Usage records appear in the account export and are deleted with the account. | same |
| Honest labelling | Every answer carries a notice that it is AI-generated, can be wrong, is not official material and is not a score. | same |

## Not done

- Bangla and Banglish answers, and checks of answer quality on real models,
  need an authorised provider.
- Citations beyond the single question and passage. Retrieval over the
  approved bank is future work.
