# Backend modules (planned boundaries)

Phase 1.1 code is organised by layer (`api/`, `services/`, `repositories/`,
`models/`, `schemas/`). That is enough for the two read-only registries that
exist today. As features arrive, each one becomes a module here with the
same internal layers and a narrow public interface. Modules talk to each
other through service functions, never by importing each other's models or
tables directly.

| Module (future) | Responsibility | Earliest phase |
|---|---|---|
| `identity` | Accounts, sessions, roles (via the chosen auth provider) | 1.9 |
| `registry` | Exams, versions, sections, subjects, topics (today: `services/exam_service.py`) | 1.1 |
| `resources` | Sources, licences, acquisition, verification (today: `services/resource_*.py`) | 1.1 |
| `content` | Reviewed, licensed questions and passages | 1.3 |
| `practice` | Practice sessions and answers | 1.4 |
| `assessment` | Scoring of objective answers; AI-assisted feedback for writing/speaking | 1.5–1.7 |
| `tutor` | AI tutor conversations | 1.8 |
| `progress` | Attempts history and analytics for a learner | 1.10 |

Rules that apply to every module:

* Public endpoints never expose restricted or unverified content
  (`services/resource_policy.py` is the single place that decides).
* AI calls go through `ai_engine` (never a provider SDK directly).
* Personal data is minimised and documented in `docs/DATA_PRIVACY.md`.
