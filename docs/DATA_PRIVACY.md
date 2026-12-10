# Data privacy

This document describes how ExamPilot AI handles personal data. It states
design intentions and current behaviour. It is not a legal compliance
claim; obtain legal advice (including on Bangladesh's data-protection rules
in force at launch) before collecting real user data.

## Current state (Phase 1.1)

- **No accounts and no personal data are collected.** All API endpoints are
  public, read-only registry data.
- The app stores only local preferences on the device: theme, language and
  server address (`shared_preferences`). Nothing is sent anywhere except
  requests to the configured server.
- API logs contain request method, path, status, duration and request ID.
  Client IP addresses are not logged by the application. Query strings are
  not logged. Secrets are redacted.
- Test fixtures contain no personal data and no real recordings (a project
  rule, checked in review).
- No analytics, advertising or crash-reporting SDKs are included.

## Planned data (later phases) and rules

| Data | Purpose | Rules |
|---|---|---|
| Account identifier, email | Sign-in (via an auth provider) | Minimal profile; no national ID numbers |
| Practice answers and results | Progress tracking | Owned by the learner; exportable and deletable |
| Essays | AI writing feedback | Sent to an AI provider only for that request; provider must not train on it (contractual setting) |
| Voice recordings | Speaking feedback | Explicit consent per feature; processed then deleted by default; retention window documented before launch |
| Device/app diagnostics | Stability | Opt-in, anonymised |

Principles:

1. **Minimise**: collect only what a feature needs.
2. **Consent**: microphone access and recording uploads are opt-in, with a
   clear explanation in English and Bangla.
3. **Minors**: many users may be under 18. Age-appropriate defaults and
   guardian consent will be designed before accounts launch.
4. **Security**: TLS in transit; encrypted storage at rest by the hosting
   provider; least-privilege database roles; secrets in a secrets manager.
5. **AI providers**: data processing terms reviewed before any provider is
   enabled; prefer providers with zero-retention options; never send more
   than the task needs.
6. **Rights**: learners can see, export and delete their data.
7. **Retention**: defined per data type before collection starts.

## Open items before collecting personal data

- Privacy notice (English and Bangla).
- Retention schedule and deletion jobs.
- Data processing agreements with hosting and AI providers.
- Decision on data residency.
