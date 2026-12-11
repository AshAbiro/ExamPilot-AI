# Known Issues & External Blockers

See also [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## External / Environment Blockers

1. **Windows Smart App Control & Low Local Disk (2.7 GB free)**: Local `flutter test`, `flutter build`, and `docker compose` cannot run on the development workstation. Mitigation: verified on GitHub Actions Linux, Windows, and macOS runners.
2. **GitHub Dependency Graph Disabled**: `dependency-review.yml` fails with HTTP 403 until the repository owner enables Dependency Graph in GitHub Settings -> Code security and analysis. `pip-audit` in `backend.yml` provides Python vulnerability scanning in the meantime.
3. **Source Access Restrictions**: BRACU sitemap returns HTTP 403; NSU robots.txt disallows automated crawling; unauthenticated GitHub API is rate-limited to 60 req/hr. Never bypassed.
4. **Human Licensing Approvals**: 337 discovered external resource records remain `discovered` (`0 approved`). Only human reviewers with genuine licence evidence may approve external resources.
5. **Paid AI Services**: `EXAMPILOT_AI_PROVIDER` remains `none` by default per authorization policy. Provider adapters (OpenAI, Anthropic, Gemini, Ollama) are implemented behind `AIGateway` alongside a clearly labeled deterministic local development mode.

## Fixed 2026-12-11 (Phase 1.3 review)
- Acquisition/processing jobs stranded as RUNNING after a worker crash or an unexpected error blocked the resource permanently (one active job per resource). Now requeued with backoff or failed when attempts are used up (`app/services/job_recovery.py`).
- A rights-blocked acquisition wrote its audit row and BLOCKED status, then the error response rolled them back. The refusal is now committed before the error is raised.
