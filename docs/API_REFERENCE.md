# API reference (v1)

Base URL in development: `http://127.0.0.1:8000`. Interactive documentation
(OpenAPI) is served at `/docs` and `/redoc` outside production
(`EXAMPILOT_DOCS_ENABLED` overrides this). The schema is at `/openapi.json`.

All endpoints in Phase 1.1 are **read-only** (`GET`) and need no
authentication. Responses are JSON. Every response carries an
`X-Request-ID` header; send your own (8–128 characters from
`A-Z a-z 0-9 . _ -`) to correlate logs, otherwise one is generated.

## Conventions

### Pagination

List endpoints accept `page` (1-based, default 1, max 10 000) and
`page_size` (default 20, max 100) and return:

```json
{ "items": [ ... ], "page": 1, "page_size": 20, "total": 8, "total_pages": 1 }
```

`total_pages` is 0 when there are no results. Results have a stable order
(exams: name, slug; resources: title, id).

### Errors

Every non-2xx response uses one shape:

```json
{
  "error": {
    "code": "not_found",
    "message": "Exam 'xyz' was not found",
    "request_id": "6f1c...",
    "details": null
  }
}
```

| HTTP | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown route, exam slug or resource id (also restricted/rejected/archived resources) |
| 405 | `method_not_allowed` | e.g. `POST` to a read-only endpoint |
| 422 | `validation_error` | Invalid query or path parameter. `details` lists `loc`, `message`, `type`; the submitted value is **not** echoed back |
| 500 | `internal_error` | Unexpected failure. No stack trace or internal detail is returned; quote the `request_id` |
| 503 | `service_unavailable` | Database unreachable |

## System endpoints

### `GET /`
Service information.
```json
{ "name": "ExamPilot AI API", "version": "0.1.0", "api": "/api/v1", "docs": "/docs" }
```
`docs` is `null` when the documentation pages are disabled.

### `GET /health`
Liveness: the process is up. Does not touch the database.
`200 {"status": "ok"}`

### `GET /ready`
Readiness: the database answers and is at the migration revision this build
expects. `200` when ready, `503` when not, with the same body shape:
```json
{
  "status": "ready",
  "checks": {
    "database":   { "status": "ok", "detail": null },
    "migrations": { "status": "ok", "detail": "revision 0001" }
  }
}
```
Database driver errors are logged server-side; the response only says
`database unreachable`.

### `GET /api/v1/version`
`{"api_version": "v1", "app_version": "0.1.0", "git_sha": null}`
(`git_sha` comes from `EXAMPILOT_GIT_SHA` when set at deploy time.)

## Exams

### `GET /api/v1/exams`
Lists exams in the registry.

| Query | Type | Notes |
|---|---|---|
| `category` | enum | `language_proficiency`, `university_admission`, `school_board`, `civil_service`, `recruitment`, `standardized_test`, `professional_certification`, `custom` |
| `family` | slug | e.g. `ielts` |
| `availability` | enum | `planned`, `in_development`, `available`, `retired` |
| `verification_status` | enum | `unverified`, `partially_verified`, `verified`, `outdated` |
| `language` | ISO 639 code | 2–3 lowercase letters, e.g. `en`, `bn` |
| `q` | text (1–100) | Case-insensitive match on name, short name or provider |
| `page`, `page_size` | int | See pagination |

Item (`ExamSummary`):
```json
{
  "slug": "ielts-academic",
  "name": "IELTS Academic",
  "short_name": "IELTS Academic",
  "family": "ielts",
  "provider_name": "IELTS Partners (British Council, IDP IELTS, Cambridge University Press & Assessment)",
  "official_website": "https://ielts.org/",
  "category": "language_proficiency",
  "supported_languages": ["en"],
  "verification_status": "partially_verified",
  "availability_status": "planned",
  "record_origin": "development_seed"
}
```
Values come from `backend/app/seed/exam_registry.yaml`.
`record_origin: development_seed` marks registry metadata intended for
local development, not curated production content.

### `GET /api/v1/exams/{exam_slug}`
`exam_slug` must match `^[a-z0-9]+(-[a-z0-9]+)*$` (max 80). Returns
`ExamDetail`: every summary field plus

| Field | Meaning |
|---|---|
| `description`, `verification_notes` | Free text, may be `null` |
| `source_references[]` | `{title, url (https), retrieved_on (date)}` supporting the metadata |
| `subjects[]` | `{slug, name, name_bn}` |
| `current_version` | The version marked current, or `null` when the format is not verified |
| `versions[]` | All versions, each `{version_label, is_current, effective_from, effective_to, verification_status, source_url, notes, sections[]}` |

Section: `{slug, name, position, duration_minutes, duration_notes,
question_count, description, verification_status, source_url}`.
`duration_minutes` is only set when the source gives a single figure;
ranges and approximations ("11–14 minutes") are kept verbatim in
`duration_notes`. `null` means "not verified", never zero.

## Resources (registry metadata only)

Resource records describe *where* material is and *what rights* are known.
They never contain the material itself.

### `GET /api/v1/resources`
Only records in `discovered`, `pending_review` or `approved` are listed.
`restricted`, `rejected` and `archived` records are invisible.

| Query | Type | Notes |
|---|---|---|
| `exam` | slug | Exam slug |
| `source` | slug | Source slug |
| `language` | enum | `en`, `bn`, `mixed`, `other` |
| `category` | enum | `sample_questions`, `past_paper`, `syllabus`, `exam_guide`, `textbook`, `dataset`, `audio`, `article`, `reference`, `other` |
| `verification_status` | enum | One of the visible statuses (others return an empty page) |
| `license_status` | enum | `unknown`, `pending_review`, `verified`, `restricted`, `rejected` |
| `page`, `page_size` | int | See pagination |

Item (`ResourceSummary`): `id` (UUID), `title`, `source {slug, name,
source_type}`, `source_url`, `resource_category`, `exam_slug`, `language`,
`publication_date`, `retrieval_date`, `license_status`,
`commercial_use_status`, `redistribution_status`, `ai_training_status`
(each `unknown | allowed | not_allowed | conditional`),
`verification_status`, `acquisition_status`, `record_origin`.

### `GET /api/v1/resources/{resource_id}`
`resource_id` is a UUID (other values give 422). Returns `ResourceDetail`:
the summary plus `license {identifier, name, category} | null`,
`subject_slug`, `exam_version_label`, `curriculum_version`,
`content_checksum`, `public_question_bank_eligible` (computed by the
licensing policy), `created_at`, `updated_at`. Hidden statuses return 404.
Internal reviewer fields (`permission_evidence`, `review_notes`) are never
returned.

## CORS

Native apps do not use CORS. For browser clients, allowed origins come from
`EXAMPILOT_CORS_ALLOW_ORIGINS` / `EXAMPILOT_CORS_ALLOW_ORIGIN_REGEX`; only
`GET` and `OPTIONS` are allowed, and `X-Request-ID` is exposed. Production
refuses wildcard and plain-http origins.

## Versioning

Breaking changes get a new prefix (`/api/v2`). Adding optional fields or
new enum values is not considered breaking; clients must tolerate unknown
enum values (the Flutter app does).
