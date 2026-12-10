# data_pipeline

Foundations for acquiring educational resources responsibly. Nothing here
scrapes websites or downloads question banks in Phase 1.1.

| Package | Status | Purpose |
|---|---|---|
| `source_registry/` | implemented | The 21 candidate sources (`sources.yaml`), validation and a polite, robots.txt-aware link checker |
| `acquisition/` | foundations | URL normalisation and SSRF protection, approved-domain/size/timeout/retry policy, audit records |
| `validators/` | foundations | File-type detection by content (magic bytes); executables are always rejected |
| `deduplication/` | foundations | SHA-256 checksums and duplicate detection |
| `collectors/` | planned | Per-source downloaders (only for sources whose licence permits it) |
| `extractors/` | planned | Text/structure extraction from approved files |
| `cleaners/` | planned | Normalisation of extracted text (Unicode, Bangla script) |

Commands:

```powershell
.venv\Scripts\python.exe -m data_pipeline.source_registry validate
.venv\Scripts\python.exe -m data_pipeline.source_registry check-links --output link_report.json
```

Policy: `docs/DATA_LICENSING_POLICY.md`, `docs/RESOURCE_REGISTRY.md`.
