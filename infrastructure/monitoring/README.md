# monitoring (planned)

The API already emits structured JSON logs with request IDs (secrets
redacted) and exposes `/health` (liveness) and `/ready` (database +
migration check). Metrics, tracing and alerting will be added once a hosting
platform is chosen.
