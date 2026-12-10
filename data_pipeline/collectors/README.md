# collectors (planned)

One collector per approved source. A collector may run only when the
source's record has `acquisition_allowed = true`, which requires a recorded
licence review. Every request goes through `acquisition.url_policy`
(SSRF guard, approved domains) and `acquisition.policy` (timeouts, size
limits, retries with back-off, rate limits), honours robots.txt and terms of
use, and writes an audit record. No collectors exist in Phase 1.1.
