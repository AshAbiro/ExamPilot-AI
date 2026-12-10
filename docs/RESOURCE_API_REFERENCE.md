# Resource API reference (Phase 1.2)

Public (no auth, read-only):
- `GET /api/v1/resources?q&exam&subject&source&organization&category&language&page&page_size`
  — only approved + publicly displayable records; no evidence, review notes or crawl details.
- `GET /api/v1/resources/{id}`
- `GET /api/v1/sources?q&category&exam` / `GET /api/v1/sources/{slug}` — directory metadata only;
  commercial platforms and rejected/archived sources hidden; `review_status` shows "discovered" = not reviewed.
- `GET /api/v1/taxonomy`

Admin (`/api/v1/admin`, mounted only when `EXAMPILOT_ADMIN_API_ENABLED=true`; loopback only unless
`EXAMPILOT_ADMIN_API_LOCAL_ONLY=false`, which production refuses). `Authorization: Bearer epa_…`
(tokens via `python -m app.cli admin-token create NAME --role viewer|reviewer|operator|admin --actor you`;
stored as SHA-256). viewer: `me, stats, sources, sources/{slug}[/quality], jobs, runs[/{id}],
resources[/{id}], changes`; reviewer: `resources/{id}/review|quarantine, evidence, evidence/{id}/verify,
permissions, changes/{id}/review`; operator: `sources/{slug}/discovery/enable|disable, suspend, resume,
sources/{slug}/jobs, jobs/{id}/cancel|retry, sources/{slug}/resources` (manual registration).
Errors: `{"error": {"code", "message", …}}`; 401 with `WWW-Authenticate: Bearer`, 403 for role/locality.
