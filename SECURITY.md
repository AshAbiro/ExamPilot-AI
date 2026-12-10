# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Until a dedicated
address is published, report vulnerabilities privately to the project owner
through the repository host's private vulnerability reporting feature (for
GitHub: *Security → Report a vulnerability*). Include steps to reproduce and
the impact you expect. You will get an acknowledgement as soon as
practical; there is no formal response-time commitment yet.

## Supported versions

Only the `main` branch is maintained. There are no releases yet.

## What is in place (Phase 1.1)

These are engineering controls, not a certification. ExamPilot AI does not
claim compliance with any law or standard.

- **Secrets**: configuration comes from environment variables or a local,
  git-ignored `.env` created with random passwords
  (`scripts/bootstrap_env.py`). Secrets are typed as `SecretStr`, redacted
  from logs (keys and free text), and never returned by the API. A test
  scans committed files for key patterns; a pre-commit hook blocks `.env`.
- **Production safety checks** (the app refuses to start otherwise): no
  wildcard or plain-http CORS origins, no weak or placeholder database
  passwords, no mock AI provider, no DEBUG logging.
- **Database**: separate roles. The API uses `exampilot_app` (DML only, no
  DDL); migrations use `exampilot_owner`. Local PostgreSQL listens on
  127.0.0.1 with SCRAM authentication; in Docker it publishes no port and
  sits on an internal network. Statement and connect timeouts are set.
- **API**: read-only public endpoints; strict input validation with
  sanitised error messages (inputs are not echoed); generic 500 responses
  with a request ID (no stack traces); security headers (CSP outside the
  docs pages, `nosniff`, frame denial, referrer policy, HSTS in
  production); validated request IDs; page size capped at 100.
- **Content protection**: restricted, rejected and archived resources are
  invisible to public endpoints; reviewer notes and permission evidence are
  never serialised; approval requires verified rights (service rule plus a
  database CHECK constraint).
- **Outbound requests**: HTTPS only and SSRF protection (only globally
  routable addresses, checked after DNS resolution and on every redirect
  hop). The link checker also honours robots.txt and sends no cookies.
  Future collectors must use the acquisition policy foundations already in
  place: approved-domain allow-lists, timeouts, size limits, retries with
  back-off and audit records.
- **Files**: type detected from content; executables always rejected;
  SHA-256 checksums.
- **Containers**: non-root user, read-only root filesystem,
  `no-new-privileges`, all capabilities dropped, health checks.
- **Supply chain**: locked dependencies (`uv.lock`), pip-audit and
  dependency review in CI, Dependabot, pinned action versions, signed and
  checksum-pinned PostgreSQL binaries for local development.

## Known gaps

There is no authentication yet (planned for Phase 1.9), so there are no
write endpoints. There is no rate limiting at the application layer: deploy
behind a gateway that provides it. See
[docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).
