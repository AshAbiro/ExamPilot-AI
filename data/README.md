# data/

Local working area for the data pipeline. **Nothing acquired is ever
committed**: only these READMEs are tracked (see `.gitignore`).

| Folder | Holds |
|---|---|
| `raw/` | Files exactly as downloaded, with checksums recorded |
| `processed/` | Extracted and cleaned text |
| `verified/` | Items that passed licence and quality review |
| `rejected/` | Items that failed review (kept briefly for audit, then deleted) |
| `metadata/` | Link-check reports, acquisition manifests |

Phase 1.1 acquires no content. Each folder is empty.
