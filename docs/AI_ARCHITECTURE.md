# AI architecture

## Goals

- Swap AI providers (cloud or local) without touching application code.
- Control cost: every call is metered; unknown prices are reported as
  unknown, never guessed.
- Fail safely: timeouts, bounded retries, validated structured output.
- Be honest: AI feedback is labelled as an estimate, never an official
  score or examiner judgement.

**Phase 1.1 connects no real provider and makes no paid calls.**
`EXAMPILOT_AI_PROVIDER=none` is the default.

## Components (`ai_engine/`)

| Module | Purpose |
|---|---|
| `providers/base.py` | `Capability` enum, the base `AIProvider` protocol and one protocol per capability: `TextGenerator`, `StructuredGenerator`, `SpeechToText`, `TextToSpeech`, `Embedder`, `PronunciationAssessor`; validated request/result dataclasses |
| `registry.py` | `ProviderRegistry`: registers providers and detects which capabilities each implements |
| `gateway.py` | `AIGateway`: the only entry point for application code. Picks the provider for a capability and applies timeouts, retries, structured-output validation and usage tracking |
| `retry.py` | `RetryPolicy` (exponential back-off with jitter, honours `retry_after`), `with_timeout` |
| `errors.py` | `AIProviderError` with an error code and `retryable` flag; HTTP status → code mapping |
| `validation.py` | `parse_structured`: validates model JSON against a Pydantic schema |
| `usage.py` | `UsageRecord`, `CostEstimator` (returns `None` when a model's price is not configured), `InMemoryUsageTracker` |
| `config.py` | `AIEngineConfig` from settings; `build_gateway`; refuses the mock provider in production |
| `providers/mock.py` | `DeterministicMockProvider` for automated tests only (fixtures, failure injection) |

```
 app code ──> await AIGateway.generate_text / generate_structured / transcribe /
                     synthesize / embed / assess_pronunciation
                 │  timeout + retry (retryable errors only)
                 │  usage + cost record
                 ▼
            ProviderRegistry ──> provider implementing the capability protocol
```

## Adding a provider (future phase, after authorisation)

1. Install the optional extra (`uv sync --extra ai-cloud` or `ai-local`).
2. Implement the relevant protocols in `ai_engine/providers/<name>.py`;
   map provider errors to `AIProviderError` codes (rate limit, timeout,
   auth, invalid request, unavailable).
3. Add prices to the cost table (from the provider's published price list,
   with the date).
4. Add contract tests with recorded, synthetic responses (no real user
   data). Never call a paid API from automated tests.
5. Evaluate on the capability's evaluation set (`ai_engine/evaluation/`)
   before enabling it.
6. Enable via configuration (`EXAMPILOT_AI_PROVIDER`), with API keys from
   the secrets manager.

## Planned capabilities

| Capability | Use | Notes |
|---|---|---|
| Text generation / structured output | Writing feedback, tutor, question drafting | Rubric-guided; output validated against schemas |
| Speech-to-text | Speaking practice transcripts | English and Bangla accuracy must be evaluated |
| Pronunciation assessment | Speaking feedback | Phoneme-level scores, clearly labelled as estimates |
| Text-to-speech | Listening practice audio | Voice licence must allow the use |
| Embeddings | Search, deduplication, recommendations | `pgvector` available in the Docker image |

## Safety and quality rules

- Generated questions go through the same human review as any resource.
- Do not send personal data beyond the task; prefer zero-retention options.
- Feedback copy states it is an AI estimate for practice.
- Language support: English and Bangla; Banglish input needs explicit
  evaluation before claims are made.
