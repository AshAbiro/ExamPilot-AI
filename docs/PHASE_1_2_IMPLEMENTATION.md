# Phase 1.2 implementation

Delivered: source registry v2 (120 candidates in 10 categories, link-checked), discovery engine and
adapters, safe fetcher, deterministic classifier, deduplication fingerprints, deny-by-default rights
with evidence and four-eyes grants, review/quarantine, discovery runs/events/snapshots/change events,
PostgreSQL job queue and opt-in scheduler, public sources/taxonomy API, tightened resource visibility,
authenticated local-only admin API, CLI (`python -m app.cli --help`), CSV/JSON export with formula
neutralisation, structured CSV/JSON import and manual registration, Flutter resource explorer
(resources, resource detail, sources, source detail; en + bn), benchmark, CI steps, migration 0002.

Windows commands (from the repository root):
```
powershell -File scripts/start.ps1                       # API
$env:PYTHONPATH='backend'; .venv\Scripts\python.exe -m app.cli import-sources --link-report data_pipeline/source_registry/reports/link_check_2026-12-10.json
.venv\Scripts\python.exe -m app.cli discover ielts-official --dry-run --max-pages 5 --actor YOUR_NAME
.venv\Scripts\python.exe -m app.cli resources stats
.venv\Scripts\python.exe -m app.cli resources export --scope public --format csv --output out.csv
```
(PowerShell scripts put the local PostgreSQL `bin` on PATH; psycopg needs its libpq.)

Not done in this phase (by instruction): bulk acquisition, extraction/OCR, question generation,
AI training, paid services.
