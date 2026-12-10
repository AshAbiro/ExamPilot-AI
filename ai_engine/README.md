# ai_engine

Provider-neutral AI layer. Application code depends on the capability
protocols in `providers/base.py` (text generation, structured output,
speech-to-text, text-to-speech, embeddings, pronunciation assessment) and
calls them through `AIGateway`, which adds timeouts, retries, structured
output validation, usage tracking and cost estimation.

Phase 1.1 status:

* No real provider is connected and no paid API is called.
* `DeterministicMockProvider` exists **for automated tests only**. The
  configuration refuses it in production (`config.py`).
* `EXAMPILOT_AI_PROVIDER=none` (the default) means AI features are
  unavailable, and the app says so instead of faking answers.

Planned packages (empty until their phase): `writing_assessment/`,
`speaking_assessment/`, `question_generation/`, `speech_recognition/`,
`text_to_speech/`, `evaluation/`. See `docs/AI_ARCHITECTURE.md`.
