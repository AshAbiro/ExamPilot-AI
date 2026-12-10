# Resource discovery architecture (Phase 1.2)

```
sources.yaml ──import-sources──▶ sources (DB)            operator: CLI / admin API
                                     │ enable / jobs
                                     ▼
          discovery_jobs (PostgreSQL queue, SKIP LOCKED, one active job per source)
                                     │ jobs work / scheduler run-once (opt-in)
                                     ▼
 DiscoveryService.run_source ──▶ DiscoveryEngine (data_pipeline, no DB I/O, no open transaction)
   gating (policy, suspension,      ├─ SafeFetcher: SSRF/DNS pinning, robots.txt, redirects re-checked,
   metadata permission)             │  rate limit, budgets, size/decompression bounds, retries
                                     ├─ adapters: direct_url, sitemap, feed, html_links, github_repository,
                                     │  huggingface_dataset (+ manual / structured_import without network)
                                     └─ RuleBasedClassifier ─▶ DiscoveryReport
                                     ▼
 persist (one transaction): upsert by canonical URL / external id, never merge across sources,
 never rewrite curated metadata (flag change events), snapshots, classifications, missing/reappeared,
 run counters, source health, ≤2000 audit events
```

Layers: `data_pipeline` (network + parsing, DB-free), `backend/app/services` (persistence, rights,
scheduler, admin), `backend/app/api` (public read API; admin API mounted only when enabled).
Only metadata is stored — never page content. Rights fields keep deny-by-default values.
