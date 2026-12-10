# Database schema

PostgreSQL 17. Migration `0001` (`backend/migrations/versions/20261210_0001_initial_registry_schema.py`)
creates everything below. All tables have a UUID primary key `id`
(`gen_random_uuid()`); most have `created_at` / `updated_at` (timestamptz,
defaulting to `now()`; `updated_at` is refreshed by the ORM on update).
Enumerations are `VARCHAR` columns with CHECK constraints listing the
allowed values (see `backend/app/models/enums.py`). Constraint names follow
a fixed convention (`pk_`, `fk_`, `uq_`, `ix_`, `ck_<table>_<name>`).

## Entity overview

```
exams ──< exam_versions ──< exam_sections
  │  \
  │   >── exam_subjects ──< subjects ──< topics (self-referencing parent)
  │
  └──< resource_records >── sources
          │      │  └──── resource_licenses
          │      └─< resource_acquisitions   (append-only audit)
          └─< verification_records           (append-only audit)
```

## Exam registry

### `exams`
| Column | Notes |
|---|---|
| `slug` | Unique; lowercase words joined by `-` |
| `name`, `short_name`, `family` | `family` groups variants (e.g. `ielts`) |
| `provider_name`, `official_website` | Website must be http(s) |
| `category` | `language_proficiency`, `university_admission`, … |
| `description` | Free text |
| `supported_languages` | `varchar[]` of language codes |
| `verification_status` | `unverified` · `partially_verified` · `verified` · `outdated` |
| `verification_notes` | What was and was not checked |
| `availability_status` | `planned` · `in_development` · `available` · `retired` (whether ExamPilot offers preparation) |
| `record_origin` | `development_seed` · `curated` · `imported` |
| `source_references` | JSONB list of `{title, url, retrieved_on}` |

### `exam_versions`
Format versions of an exam. `UNIQUE (exam_id, version_label)`; a partial
unique index allows **at most one** `is_current = true` per exam.
`effective_to >= effective_from` when both are set. Cascade-deleted with
the exam.

### `exam_sections`
Sections of a version: `slug`, `name`, `position` (≥ 1, unique per version),
`duration_minutes` (> 0 or null), `duration_notes` (verbatim ranges or
approximations), `question_count` (> 0 or null), `description`,
`verification_status`, `source_url`. Null means "not verified".

### `subjects`, `exam_subjects`, `topics`
Subjects have English and Bangla names. `exam_subjects` is the many-to-many
link (deleting a subject in use is restricted). Topics belong to a subject
and may have a parent topic (not itself); `UNIQUE (subject_id, slug)`.

## Resource registry

### `sources`
Organisations or sites that may hold useful material.

| Column | Notes |
|---|---|
| `slug`, `name`, `organization` | |
| `base_url` | Unique, must be https |
| `source_type` | `official_exam_provider`, `educational_institution`, `government_organization`, `research_dataset_repository`, `open_educational_resource`, `commercial_educational_provider`, `other` |
| `is_potential_licensing_partner` | Flag for outreach |
| `country` (ISO-2), `languages`, `terms_url`, `licensing_notes`, `notes` | |
| `review_status` | `discovered` · `pending_review` · `approved` · `restricted` · `rejected` · `archived` |
| `acquisition_allowed` | Default false. **CHECK: may be true only when `review_status = 'approved'`** |
| `rate_limit_per_minute` | 1–600 or null |
| `link_check_status`, `link_last_checked_at` | `unchecked` · `reachable` · `redirected` · `unreachable` · `blocked_by_policy` |
| `record_origin` | |

### `resource_licenses`
Licence catalogue: `identifier` (unique, e.g. `CC-BY-4.0`, `UNKNOWN`),
`name`, `category` (`official_reference`, `public_domain`, `open_license`,
`commercial_license`, `research_only`, `user_authorized_private`,
`copyright_restricted`, `unknown`, `original_ai_assisted`,
`original_human_authored`), `url`, default permissions
`commercial_use` / `redistribution` / `ai_training`
(`unknown` · `allowed` · `not_allowed` · `conditional`),
`requires_attribution`, `notes`. 13 licences are seeded.

### `resource_records`
One item (a page, a PDF, a dataset). Metadata only; no content is stored.

| Column | Notes |
|---|---|
| `title`, `source_id` (RESTRICT), `source_url` (unique, http/https) | |
| `resource_category` | `sample_questions`, `past_paper`, `syllabus`, `exam_guide`, `textbook`, `dataset`, `audio`, `article`, `reference`, `other` |
| `exam_id`, `exam_version_id`, `subject_id` | Optional links (SET NULL on delete) |
| `language` | `en` · `bn` · `mixed` · `other` |
| `publication_date`, `retrieval_date` | Publication not after retrieval |
| `content_checksum` | SHA-256 hex; **partial unique index** (duplicates rejected) |
| `license_id` (RESTRICT), `license_status` | `unknown` (default) · `pending_review` · `verified` · `restricted` · `rejected` |
| `permission_evidence` | Internal; never exposed by the API |
| `commercial_use_status`, `redistribution_status`, `ai_training_status` | Default `unknown` |
| `verification_status` | Review workflow status (default `discovered`) |
| `acquisition_status` | `not_acquired` · `metadata_only` · `queued` · `acquired` · `failed` · `blocked`. **CHECK: `acquired` requires a checksum** |
| `review_notes` | Internal; never exposed |
| `curriculum_version`, `record_origin` | |

**CHECK `approved_requires_verified_rights`**: a record can only be
`approved` when `license_status = 'verified'`, a licence is linked, and
non-empty `permission_evidence` exists. The service layer applies the same
rule (plus "licence category is not unknown/copyright-restricted") and
returns a clear error; the constraint guarantees it even if code forgets.

### `resource_acquisitions` (audit)
One row per acquisition attempt: `status` (`pending`, `succeeded`,
`failed`, `blocked`, `skipped`), `requested_url`, `final_url`,
`http_status` (100–599), `content_type`, `byte_size` (≥ 0),
`content_checksum`, `storage_path`, `robots_allowed`, `error_code`,
`error_message`, `initiated_by`, `started_at`, `completed_at`
(≥ `started_at`). The resource cannot be deleted while audit rows exist.

### `verification_records` (audit)
One row per review decision: `reviewer_id`, `previous_status`,
`new_status`, `license_status` at the time, non-empty `decision_notes`,
`evidence_url`, `created_at`. Append-only by convention; the resource
cannot be deleted while rows exist.

## Roles and privileges

| Role | Privileges |
|---|---|
| `exampilot_owner` | Owns the database and `public` schema; runs migrations |
| `exampilot_app` | `CONNECT`; `USAGE` on schema; `SELECT, INSERT, UPDATE, DELETE` on tables (default privileges); no DDL |

`PUBLIC` has no `CREATE` on the schema and no database privileges.
Verified locally: the app role gets "permission denied for schema public"
on `CREATE TABLE`.

## Migration practice

- Generate with `alembic revision --autogenerate`, then review by hand.
- `alembic check` must report no differences (a test enforces it).
- Tests run downgrade-to-base and upgrade-to-head on the test database.
- Never edit a merged migration. For destructive changes use
  expand → migrate data → contract across releases.
- Back up before applying migrations in any shared environment.

## Future (not in 0001)

Users and authentication (Phase 1.9), questions and passages, practice
sessions and attempts, embeddings (`pgvector`, already available in the
Docker image but not enabled).

## Migration 0002 (Phase 1.2)

New tables: discovery_jobs, discovery_runs, discovery_events, resource_snapshots, resource_classifications, change_events, license_evidence, permission_changes, admin_api_tokens. New columns on sources (category, authority, codes, crawl policy, approved domains, discovery config/state, robots and health counters, permissions) and resource_records (discovery provenance, HTTP validators, fingerprints, codes, nine permission statuses, rights expiry). Enum additions: source category `professional_exam`, record origin `discovery`. All new rights columns default to `unknown`.
