# Resource discovery security review (2026-12-11)

| Threat | Control | Test evidence |
|---|---|---|
| SSRF / private IPs | URL validation + resolver; DNS pinned per connection | test_discovery_http (SSRF cases) |
| DNS rebinding | `PinnedDnsBackend` connects to the validated IP | test_discovery_http |
| Redirect allowlist bypass | every hop re-validated (scheme, domain, IP, robots) | redirect tests |
| XXE / billion laughs | defusedxml, entities forbidden | test_discovery_parsers |
| Unbounded requests | per-run request/page/item budgets, per-host delay, robots Crawl-delay ≤30 s | budget tests |
| Oversized / compressed bombs | streamed size caps; bounded gzip/deflate; br/base64 refused | gzip bomb tests |
| Unsafe schemes | http(s) only | url_policy tests |
| Credential leakage | no credentials sent; tokens hashed; logs redacted | test_api_admin, logging tests |
| SQL injection | SQLAlchemy parameters; LIKE wildcards escaped | test_api_resources (`%%`, `_`) |
| CSV injection | formula prefixes (incl. full-width) neutralised | test_cli export test |
| Auth bypass / access control | admin API off by default, loopback-only, bearer + roles | test_api_admin |
| Unauthorised approval | DB constraint + four-eyes evidence rules | test_rights_service |
| Sensitive metadata exposure | public schemas exclude internals | test_api_resources, test_api_sources |
| Malicious HTML / prompt injection | content parsed as data, text cleaned, never executed or used as instructions | engine untrusted-content test |
| Races | unique URL upsert ON CONFLICT; one active job per source index | scheduler tests |
| Uncontrolled scheduling | scheduler disabled by default; foreground only | test_scheduler |

Mutation checks: removing the public-display filter, the cross-source guard, the four-eyes check or the
GitHub quota detection each makes its regression test fail (verified 2026-12-11).

Remaining limitations: admin tokens are bearer secrets without rotation policy; no per-user accounts
(Phase 1.1 has no student auth); local-only admin relies on the client address seen by the app
(do not put it behind a proxy without revisiting); robots.txt is not a licence.
