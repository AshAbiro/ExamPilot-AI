# Resource registry

The registry records **where** useful study material might be and **what
we know about the rights** to it. It never stores the material itself. In
Phase 1.1 nothing was downloaded from any source.

Files:

- `data_pipeline/source_registry/sources.yaml`: the 21 sources (validated
  by `python -m data_pipeline.source_registry validate`).
- `backend/app/seed/licenses.yaml`: 13 licence definitions.
- `backend/app/seed/resources.yaml`: 4 example resource records (metadata
  for public pages, all `discovered`, licence `unknown`).

Import into the database (idempotent; never overrides review decisions):

```powershell
.venv\Scripts\python.exe -m app.cli import-sources [--link-report <file>]
.venv\Scripts\python.exe -m app.cli seed-dev        # exams + licences + sources + resources
```

## Sources and link check

Link check run on **2026-12-10** with the registry's checker (HEAD
request, ranged GET fallback, robots.txt honoured, one request at a time,
no cookies, SSRF checks on every redirect hop). "Reachable" only means the
home page answered. It says nothing about permission to use content.

| # | Slug | Organisation | Type | Link check |
|---|---|---|---|---|
| 1 | `ielts-official` | IELTS (ielts.org) | Official exam provider | Reachable (200) |
| 2 | `british-council-bangladesh` | British Council Bangladesh | Official exam provider | Unreachable (read timeout) |
| 3 | `idp-ielts-bangladesh` | IDP IELTS Bangladesh | Official exam provider | Reachable (200) |
| 4 | `cambridge-english` | Cambridge English | Official exam provider | Reachable (200) |
| 5 | `bracu-admissions-sample-questions` | BRAC University | Educational institution | Unreachable (HTTP 403 to automated client) |
| 6 | `nsu-admissions` | North South University | Educational institution | Not checked: robots.txt disallows |
| 7 | `aiub` | AIUB | Educational institution | Reachable (200) |
| 8 | `iub` | Independent University, Bangladesh | Educational institution | Unreachable (connection error) |
| 9 | `ewu` | East West University | Educational institution | Reachable (200) |
| 10 | `uiu` | United International University | Educational institution | Reachable (200) |
| 11 | `nctb` | National Curriculum and Textbook Board | Government organisation | Unreachable (connection error) |
| 12 | `dhaka-education-board` | Board of Intermediate and Secondary Education, Dhaka | Government organisation | Redirected to a bot-challenge page |
| 13 | `bpsc` | Bangladesh Public Service Commission | Government organisation | Reachable (200) |
| 14 | `huggingface-datasets` | Hugging Face | Research dataset repository | Reachable (200) |
| 15 | `openslr` | OpenSLR | Research dataset repository | Reachable (200) |
| 16 | `project-gutenberg` | Project Gutenberg | Open educational resource | Reachable (200) |
| 17 | `princeton-wordnet` | Princeton WordNet | Research dataset repository | Reachable (206) |
| 18 | `world-bank-open-data` | World Bank | Research dataset repository | Not checked: robots.txt disallows |
| 19 | `wikimedia-commons` | Wikimedia Commons | Open educational resource | Redirected to Main_Page |
| 20 | `benqa` | BEnQA (GitHub) | Research dataset repository | Reachable (200) |
| 21 | `banglabert` | BanglaBERT (GitHub) | Research dataset repository | Reachable (200) |

Totals: 13 reachable, 2 redirected, 4 unreachable, 2 blocked by robots.txt.
Totals by type: official exam provider 4, educational institution 6,
government 3, research dataset repository 6, open educational resource 2.

Unreachable results can be temporary or caused by bot protection. They
were **not** retried with browser-like headers or other workarounds. The
two robots.txt-blocked sites were not fetched at all.

All sources are stored as `review_status = discovered`,
`acquisition_allowed = false`. The database rejects
`acquisition_allowed = true` unless a source is `approved`.

## Licences (seed)

`UNKNOWN` (the default for anything not reviewed), `ALL-RIGHTS-RESERVED`,
`OFFICIAL-REFERENCE-ONLY`, `PUBLIC-DOMAIN`, `CC0-1.0`, `CC-BY-4.0`,
`CC-BY-SA-4.0`, `CC-BY-NC-4.0`, `RESEARCH-ONLY`, `COMMERCIAL-LICENSE`,
`USER-AUTHORIZED-PRIVATE`, `ORIGINAL-HUMAN`, `ORIGINAL-AI-ASSISTED`. Each
carries default commercial-use, redistribution and AI-training permissions.
A specific resource may be stricter than its licence's defaults (for
example, a dataset whose terms add restrictions).

## Review workflow

```
discovered ──> pending_review ──> approved
     │               │   ▲            │
     │               ▼   │            ▼
     ├──────────> restricted <─────────┤
     ├──────────> rejected             │
     └──────────> archived <───────────┘   (archived → pending_review to reopen)
```

Exact allowed transitions: `backend/app/services/resource_policy.py`
(`ALLOWED_TRANSITIONS`). Every decision needs a reviewer ID and notes and
creates a `verification_records` row.

**Approval requires** all of: licence status `verified`; a linked licence
whose category is not `unknown` or `copyright_restricted`; written
permission evidence. The database enforces the core of this rule as well.

**Public question bank** eligibility additionally requires redistribution
*and* commercial use to be `allowed`. **AI training** eligibility requires
`ai_training_status = allowed`. Approval alone grants neither.

## Adding a source

1. Add an entry to `sources.yaml` (https URL, type, languages, terms URL
   if known, licensing notes). Leave rights unknown.
2. `python -m data_pipeline.source_registry validate`
3. Optionally run `check-links`, then `python -m app.cli import-sources`.
4. A reviewer reads the terms of use and records the decision. Do not set
   `acquisition_allowed` until the source is approved.
