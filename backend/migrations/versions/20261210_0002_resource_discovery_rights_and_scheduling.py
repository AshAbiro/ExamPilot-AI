"""resource discovery, rights and scheduling

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10 17:33:34.817382+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# ---------------------------------------------------------------------------
# Hand-written parts. Autogenerate does not detect CHECK constraints added to
# existing tables, nor new values of VARCHAR+CHECK enums (app.db.base.str_enum).
# ---------------------------------------------------------------------------
_PERMISSION_OLD = ("unknown", "allowed", "not_allowed", "conditional")
_PERMISSION_NEW = (*_PERMISSION_OLD, "pending_review", "expired")
_CATEGORY_OLD = (
    "sample_questions",
    "past_paper",
    "syllabus",
    "exam_guide",
    "textbook",
    "dataset",
    "audio",
    "article",
    "reference",
    "other",
)
_CATEGORY_NEW = (
    *_CATEGORY_OLD,
    "prospectus",
    "admission_circular",
    "exam_notice",
    "marking_scheme",
    "assessment_rubric",
    "study_guide",
    "research_paper",
    "transcript",
    "video",
    "image",
    "statistical_dataset",
    "vocabulary_resource",
    "unknown",
)
_LANGUAGE_OLD = ("en", "bn", "mixed", "other")
_LANGUAGE_NEW = (*_LANGUAGE_OLD, "unknown")
_ORIGIN_OLD = ("development_seed", "curated", "imported")
_ORIGIN_NEW = (*_ORIGIN_OLD, "discovery")

# (table, constraint name suffix, column, old values, new values, downgrade fallback)
_ENUM_CHECKS = (
    ("exams", "exam_record_origin", "record_origin", _ORIGIN_OLD, _ORIGIN_NEW, "imported"),
    ("sources", "source_record_origin", "record_origin", _ORIGIN_OLD, _ORIGIN_NEW, "imported"),
    (
        "resource_records",
        "resource_record_origin",
        "record_origin",
        _ORIGIN_OLD,
        _ORIGIN_NEW,
        "imported",
    ),
    (
        "resource_licenses",
        "license_commercial_use",
        "commercial_use",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_licenses",
        "license_redistribution",
        "redistribution",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_licenses",
        "license_ai_training",
        "ai_training",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_records",
        "resource_commercial_use_status",
        "commercial_use_status",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_records",
        "resource_redistribution_status",
        "redistribution_status",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_records",
        "resource_ai_training_status",
        "ai_training_status",
        _PERMISSION_OLD,
        _PERMISSION_NEW,
        "unknown",
    ),
    (
        "resource_records",
        "resource_category",
        "resource_category",
        _CATEGORY_OLD,
        _CATEGORY_NEW,
        "other",
    ),
    ("resource_records", "resource_language", "language", _LANGUAGE_OLD, _LANGUAGE_NEW, "other"),
)

_TABLE_CHECKS = (
    (
        "sources",
        "discovery_requires_policy",
        "NOT discovery_enabled OR (crawl_policy <> 'none' AND suspended_at IS NULL)",
    ),
    (
        "sources",
        "discovery_requires_metadata_permission",
        "NOT discovery_enabled OR metadata_collection_status NOT IN ('not_allowed', 'expired')",
    ),
    ("sources", "consecutive_failures_non_negative", "consecutive_failures >= 0"),
    (
        "sources",
        "check_counters_consistent",
        "successful_checks >= 0 AND total_checks >= successful_checks",
    ),
    ("sources", "canonical_url_https", "canonical_url IS NULL OR canonical_url ~ '^https://'"),
    (
        "sources",
        "suspension_requires_reason",
        "suspended_at IS NULL OR length(btrim(suspension_reason)) > 0",
    ),
    (
        "resource_records",
        "http_status_range",
        "http_status IS NULL OR http_status BETWEEN 100 AND 599",
    ),
    (
        "resource_records",
        "title_fingerprint_sha256",
        "title_fingerprint IS NULL OR title_fingerprint ~ '^[0-9a-f]{64}$'",
    ),
    (
        "resource_records",
        "metadata_fingerprint_sha256",
        "metadata_fingerprint IS NULL OR metadata_fingerprint ~ '^[0-9a-f]{64}$'",
    ),
    (
        "resource_records",
        "not_duplicate_of_itself",
        "possible_duplicate_of_id IS NULL OR possible_duplicate_of_id <> id",
    ),
)


def _in_list(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def _replace_enum_checks(*, upgrade: bool) -> None:
    for table, name, column, old, new, fallback in _ENUM_CHECKS:
        if not upgrade:
            # Map values that the old schema does not know to a safe fallback.
            op.execute(
                # Identifiers come from the constants above, never from input.
                sa.text(
                    f"UPDATE {table} SET {column} = :fallback WHERE NOT ({_in_list(column, old)})"  # noqa: S608
                ).bindparams(fallback=fallback)
            )
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(
            op.f(f"ck_{table}_{name}"), table, _in_list(column, new if upgrade else old)
        )


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "admin_api_tokens",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "viewer",
                "reviewer",
                "operator",
                "admin",
                name="admin_role",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_admin_api_tokens_token_hash_sha256")
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name=op.f("ck_admin_api_tokens_name_present")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_api_tokens")),
        sa.UniqueConstraint("name", name=op.f("uq_admin_api_tokens_name")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_admin_api_tokens_token_hash")),
    )
    op.create_table(
        "discovery_jobs",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "running",
                "succeeded",
                "partially_succeeded",
                "failed",
                "cancelled",
                name="discovery_job_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="queued",
            nullable=False,
        ),
        sa.Column(
            "trigger",
            sa.Enum(
                "manual",
                "scheduled",
                "retry",
                name="discovery_job_trigger",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("dry_run", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("max_pages", sa.Integer(), server_default=sa.text("50"), nullable=False),
        sa.Column("requested_by", sa.String(length=120), nullable=False),
        sa.Column("retry_of_id", sa.Uuid(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=120), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "cancel_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'running' OR (locked_by IS NOT NULL AND locked_at IS NOT NULL)",
            name=op.f("ck_discovery_jobs_running_requires_lock"),
        ),
        sa.CheckConstraint(
            "attempts >= 0 AND attempts <= max_attempts",
            name=op.f("ck_discovery_jobs_attempts_range"),
        ),
        sa.CheckConstraint(
            "max_attempts BETWEEN 1 AND 10", name=op.f("ck_discovery_jobs_max_attempts_range")
        ),
        sa.CheckConstraint(
            "max_pages BETWEEN 1 AND 1000", name=op.f("ck_discovery_jobs_max_pages_range")
        ),
        sa.ForeignKeyConstraint(
            ["retry_of_id"],
            ["discovery_jobs.id"],
            name=op.f("fk_discovery_jobs_retry_of_id_discovery_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_discovery_jobs_source_id_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_jobs")),
    )
    op.create_index(
        op.f("ix_discovery_jobs_source_id"), "discovery_jobs", ["source_id"], unique=False
    )
    op.create_index(
        "ix_discovery_jobs_status_due",
        "discovery_jobs",
        ["status", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "uq_discovery_jobs_active_per_source",
        "discovery_jobs",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_table(
        "discovery_runs",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "running",
                "succeeded",
                "partially_succeeded",
                "failed",
                "cancelled",
                name="discovery_run_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="running",
            nullable=False,
        ),
        sa.Column("dry_run", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "methods",
            postgresql.ARRAY(sa.String(length=40)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
        sa.Column("initiated_by", sa.String(length=120), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("complete", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("pages_fetched", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("requests_made", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("items_found", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("resources_created", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("resources_updated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("resources_unchanged", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("duplicates", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("errors", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("changes_detected", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status = 'running' OR finished_at IS NOT NULL",
            name=op.f("ck_discovery_runs_finished_when_not_running"),
        ),
        sa.CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at",
            name=op.f("ck_discovery_runs_finished_after_start"),
        ),
        sa.CheckConstraint(
            "pages_fetched >= 0 AND requests_made >= 0 AND items_found >= 0 AND resources_created >= 0 AND resources_updated >= 0 AND resources_unchanged >= 0 AND duplicates >= 0 AND errors >= 0 AND changes_detected >= 0",
            name=op.f("ck_discovery_runs_counters_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["discovery_jobs.id"],
            name=op.f("fk_discovery_runs_job_id_discovery_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_discovery_runs_source_id_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_runs")),
    )
    op.create_index(op.f("ix_discovery_runs_job_id"), "discovery_runs", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_discovery_runs_source_id"), "discovery_runs", ["source_id"], unique=False
    )
    op.create_index(
        "ix_discovery_runs_source_started",
        "discovery_runs",
        ["source_id", "started_at"],
        unique=False,
    )
    op.create_index(op.f("ix_discovery_runs_status"), "discovery_runs", ["status"], unique=False)
    op.create_table(
        "discovery_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column(
            "outcome",
            sa.Enum(
                "succeeded",
                "not_modified",
                "failed",
                "blocked",
                "skipped",
                name="discovery_event_outcome",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("url", sa.String(length=2000), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599",
            name=op.f("ck_discovery_events_http_status_range"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["discovery_runs.id"],
            name=op.f("fk_discovery_events_run_id_discovery_runs"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_events")),
    )
    op.create_index(
        op.f("ix_discovery_events_run_id"), "discovery_events", ["run_id"], unique=False
    )
    op.create_table(
        "change_events",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "change_type",
            sa.Enum(
                "new_resource",
                "removed",
                "reappeared",
                "title_changed",
                "description_changed",
                "publication_date_changed",
                "redirect_changed",
                "etag_changed",
                "last_modified_changed",
                "license_reference_changed",
                name="change_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column(
            "requires_verification", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "acknowledged",
                "dismissed",
                name="change_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status = 'open' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name=op.f("ck_change_events_closed_requires_reviewer"),
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resource_records.id"],
            name=op.f("fk_change_events_resource_id_resource_records"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["discovery_runs.id"],
            name=op.f("fk_change_events_run_id_discovery_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_change_events_source_id_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_events")),
    )
    op.create_index(
        op.f("ix_change_events_resource_id"), "change_events", ["resource_id"], unique=False
    )
    op.create_index(op.f("ix_change_events_run_id"), "change_events", ["run_id"], unique=False)
    op.create_index(
        op.f("ix_change_events_source_id"), "change_events", ["source_id"], unique=False
    )
    op.create_index(
        "ix_change_events_status_created", "change_events", ["status", "created_at"], unique=False
    )
    op.create_table(
        "license_evidence",
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column(
            "evidence_type",
            sa.Enum(
                "terms_of_use",
                "license_file",
                "dataset_card",
                "written_permission",
                "contract",
                "public_domain_statement",
                "other",
                name="evidence_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("url", sa.String(length=2000), nullable=True),
        sa.Column("license_id", sa.Uuid(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.String(length=120), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("verified_by", sa.String(length=120), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "url IS NULL OR url ~ '^https?://'", name=op.f("ck_license_evidence_url_scheme")
        ),
        sa.CheckConstraint(
            "(source_id IS NOT NULL AND resource_id IS NULL) OR (source_id IS NULL AND resource_id IS NOT NULL)",
            name=op.f("ck_license_evidence_exactly_one_subject"),
        ),
        sa.CheckConstraint(
            "NOT verified OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name=op.f("ck_license_evidence_verified_requires_reviewer"),
        ),
        sa.CheckConstraint(
            "NOT verified OR verified_by <> recorded_by",
            name=op.f("ck_license_evidence_verifier_differs_from_recorder"),
        ),
        sa.CheckConstraint(
            "length(btrim(summary)) > 0", name=op.f("ck_license_evidence_summary_present")
        ),
        sa.ForeignKeyConstraint(
            ["license_id"],
            ["resource_licenses.id"],
            name=op.f("fk_license_evidence_license_id_resource_licenses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resource_records.id"],
            name=op.f("fk_license_evidence_resource_id_resource_records"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_license_evidence_source_id_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_license_evidence")),
    )
    op.create_index(
        op.f("ix_license_evidence_resource_id"), "license_evidence", ["resource_id"], unique=False
    )
    op.create_index(
        op.f("ix_license_evidence_source_id"), "license_evidence", ["source_id"], unique=False
    )
    op.create_table(
        "resource_classifications",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column(
            "dimension",
            sa.Enum(
                "exam",
                "subject",
                "resource_type",
                "language",
                name="classification_dimension",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("value", sa.String(length=80), nullable=False),
        sa.Column(
            "confidence",
            sa.Enum(
                "none",
                "low",
                "medium",
                "high",
                name="classification_confidence",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("classifier", sa.String(length=40), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resource_records.id"],
            name=op.f("fk_resource_classifications_resource_id_resource_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_classifications")),
        sa.UniqueConstraint(
            "resource_id",
            "dimension",
            "value",
            "classifier",
            name=op.f("uq_resource_classifications_resource_id_dimension_value_classifier"),
        ),
    )
    op.create_index(
        "ix_resource_classifications_dimension_value",
        "resource_classifications",
        ["dimension", "value"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resource_classifications_resource_id"),
        "resource_classifications",
        ["resource_id"],
        unique=False,
    )
    op.create_table(
        "resource_snapshots",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("final_url", sa.String(length=2000), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("http_etag", sa.String(length=300), nullable=True),
        sa.Column("http_last_modified", sa.String(length=100), nullable=True),
        sa.Column("content_type", sa.String(length=200), nullable=True),
        sa.Column("declared_license", sa.String(length=200), nullable=True),
        sa.Column("metadata_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599",
            name=op.f("ck_resource_snapshots_http_status_range"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_resource_snapshots_version_positive")),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resource_records.id"],
            name=op.f("fk_resource_snapshots_resource_id_resource_records"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["discovery_runs.id"],
            name=op.f("fk_resource_snapshots_run_id_discovery_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_snapshots")),
        sa.UniqueConstraint(
            "resource_id", "version", name=op.f("uq_resource_snapshots_resource_id_version")
        ),
    )
    op.create_index(
        op.f("ix_resource_snapshots_resource_id"),
        "resource_snapshots",
        ["resource_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resource_snapshots_run_id"), "resource_snapshots", ["run_id"], unique=False
    )
    op.create_table(
        "permission_changes",
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column(
            "permission",
            sa.Enum(
                "metadata_discovery",
                "download",
                "internal_processing",
                "storage",
                "commercial_use",
                "redistribution",
                "derivative_works",
                "ai_training",
                "public_display",
                name="permission_kind",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "previous_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="permission_previous_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "new_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="permission_new_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("changed_by", sa.String(length=120), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "new_status NOT IN ('allowed', 'conditional') OR evidence_id IS NOT NULL",
            name=op.f("ck_permission_changes_grant_requires_evidence"),
        ),
        sa.CheckConstraint(
            "(source_id IS NOT NULL AND resource_id IS NULL) OR (source_id IS NULL AND resource_id IS NOT NULL)",
            name=op.f("ck_permission_changes_exactly_one_subject"),
        ),
        sa.CheckConstraint(
            "length(btrim(reason)) > 0", name=op.f("ck_permission_changes_reason_present")
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["license_evidence.id"],
            name=op.f("fk_permission_changes_evidence_id_license_evidence"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resource_records.id"],
            name=op.f("fk_permission_changes_resource_id_resource_records"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_permission_changes_source_id_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permission_changes")),
    )
    op.create_index(
        op.f("ix_permission_changes_resource_id"),
        "permission_changes",
        ["resource_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_permission_changes_source_id"), "permission_changes", ["source_id"], unique=False
    )
    op.add_column("resource_records", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "resource_records", sa.Column("discovered_url", sa.String(length=2000), nullable=True)
    )
    op.add_column("resource_records", sa.Column("final_url", sa.String(length=2000), nullable=True))
    op.add_column(
        "resource_records", sa.Column("external_id", sa.String(length=300), nullable=True)
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "discovery_method",
            sa.Enum(
                "direct_url",
                "sitemap",
                "feed",
                "html_links",
                "github_repository",
                "huggingface_dataset",
                "manual",
                "structured_import",
                name="resource_discovery_method",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "resource_records", sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("missing_since", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("resource_records", sa.Column("last_run_id", sa.Uuid(), nullable=True))
    op.add_column("resource_records", sa.Column("http_status", sa.Integer(), nullable=True))
    op.add_column("resource_records", sa.Column("http_etag", sa.String(length=300), nullable=True))
    op.add_column(
        "resource_records", sa.Column("http_last_modified", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("content_type", sa.String(length=200), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("declared_license", sa.String(length=200), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("title_fingerprint", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("metadata_fingerprint", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "resource_records", sa.Column("possible_duplicate_of_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "exam_codes",
            postgresql.ARRAY(sa.String(length=80)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "subject_codes",
            postgresql.ARRAY(sa.String(length=80)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "classification_confidence",
            sa.Enum(
                "none",
                "low",
                "medium",
                "high",
                name="resource_classification_confidence",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="none",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "metadata_discovery_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_metadata_discovery_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "download_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_download_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "internal_processing_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_internal_processing_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "storage_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_storage_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "derivative_works_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_derivative_works_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column(
            "public_display_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="resource_public_display_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "resource_records",
        sa.Column("rights_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_resource_records_exam_codes",
        "resource_records",
        ["exam_codes"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        op.f("ix_resource_records_last_run_id"), "resource_records", ["last_run_id"], unique=False
    )
    op.create_index(
        op.f("ix_resource_records_possible_duplicate_of_id"),
        "resource_records",
        ["possible_duplicate_of_id"],
        unique=False,
    )
    op.create_index(
        "ix_resource_records_source_last_seen",
        "resource_records",
        ["source_id", "last_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_resource_records_subject_codes",
        "resource_records",
        ["subject_codes"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        op.f("ix_resource_records_title_fingerprint"),
        "resource_records",
        ["title_fingerprint"],
        unique=False,
    )
    op.create_index(
        "uq_resource_records_external_id",
        "resource_records",
        ["external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )
    op.create_foreign_key(
        op.f("fk_resource_records_possible_duplicate_of_id_resource_records"),
        "resource_records",
        "resource_records",
        ["possible_duplicate_of_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_resource_records_last_run_id_discovery_runs"),
        "resource_records",
        "discovery_runs",
        ["last_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("sources", sa.Column("canonical_url", sa.String(length=500), nullable=True))
    op.add_column(
        "sources",
        sa.Column(
            "category",
            sa.Enum(
                "english_proficiency",
                "university_admission",
                "national_academic",
                "government_employment",
                "international_exam",
                "professional_exam",
                "open_educational_resource",
                "research_dataset",
                "current_affairs",
                "commercial_platform",
                "other",
                name="source_category",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="other",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "authority_level",
            sa.Enum(
                "official_exam_body",
                "government",
                "academic_institution",
                "international_organization",
                "research_publisher",
                "open_community",
                "news_agency",
                "commercial",
                "unknown",
                name="source_authority_level",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "exam_codes",
            postgresql.ARRAY(sa.String(length=80)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "subject_codes",
            postgresql.ARRAY(sa.String(length=80)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "geographic_relevance",
            postgresql.ARRAY(sa.String(length=20)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column("sources", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("sources", sa.Column("licensing_url", sa.String(length=1000), nullable=True))
    op.add_column("sources", sa.Column("review_notes", sa.Text(), nullable=True))
    op.add_column(
        "sources",
        sa.Column(
            "license_verification_status",
            sa.Enum(
                "unknown",
                "pending_review",
                "verified",
                "restricted",
                "rejected",
                name="source_license_verification_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "metadata_collection_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="source_metadata_collection_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "commercial_use_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="source_commercial_use_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "redistribution_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="source_redistribution_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "ai_training_status",
            sa.Enum(
                "unknown",
                "allowed",
                "not_allowed",
                "conditional",
                "pending_review",
                "expired",
                name="source_ai_training_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "requires_manual_approval", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "crawl_policy",
            sa.Enum(
                "none",
                "api_only",
                "feeds_and_sitemaps",
                "bounded_links",
                name="source_crawl_policy",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="none",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "approved_domains",
            postgresql.ARRAY(sa.String(length=253)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "discovery_methods",
            postgresql.ARRAY(sa.String(length=40)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "discovery_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "discovery_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "discovery_frequency",
            sa.Enum(
                "manual",
                "daily",
                "weekly",
                "monthly",
                name="source_discovery_frequency",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="manual",
            nullable=False,
        ),
    )
    op.add_column(
        "sources",
        sa.Column(
            "robots_status",
            sa.Enum(
                "unknown",
                "allowed",
                "partially_allowed",
                "disallowed",
                "unavailable",
                name="source_robots_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            server_default="unknown",
            nullable=False,
        ),
    )
    op.add_column(
        "sources", sa.Column("robots_checked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("sources", sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sources", sa.Column("suspension_reason", sa.Text(), nullable=True))
    op.add_column(
        "sources", sa.Column("last_attempted_check_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "sources", sa.Column("last_successful_check_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("sources", sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "sources",
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
    )
    op.add_column(
        "sources",
        sa.Column("total_checks", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "sources",
        sa.Column("successful_checks", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_index(op.f("ix_sources_category"), "sources", ["category"], unique=False)
    op.create_index(
        "ix_sources_exam_codes", "sources", ["exam_codes"], unique=False, postgresql_using="gin"
    )
    op.create_index(
        "ix_sources_next_check_at",
        "sources",
        ["next_check_at"],
        unique=False,
        postgresql_where=sa.text("discovery_enabled"),
    )
    # ### end Alembic commands ###
    _replace_enum_checks(upgrade=True)
    for table, name, condition in _TABLE_CHECKS:
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition)


def downgrade() -> None:
    for table, name, _condition in _TABLE_CHECKS:
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    _replace_enum_checks(upgrade=False)
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(
        "ix_sources_next_check_at",
        table_name="sources",
        postgresql_where=sa.text("discovery_enabled"),
    )
    op.drop_index("ix_sources_exam_codes", table_name="sources", postgresql_using="gin")
    op.drop_index(op.f("ix_sources_category"), table_name="sources")
    op.drop_column("sources", "successful_checks")
    op.drop_column("sources", "total_checks")
    op.drop_column("sources", "consecutive_failures")
    op.drop_column("sources", "next_check_at")
    op.drop_column("sources", "last_successful_check_at")
    op.drop_column("sources", "last_attempted_check_at")
    op.drop_column("sources", "suspension_reason")
    op.drop_column("sources", "suspended_at")
    op.drop_column("sources", "robots_checked_at")
    op.drop_column("sources", "robots_status")
    op.drop_column("sources", "discovery_frequency")
    op.drop_column("sources", "discovery_enabled")
    op.drop_column("sources", "discovery_config")
    op.drop_column("sources", "discovery_methods")
    op.drop_column("sources", "approved_domains")
    op.drop_column("sources", "crawl_policy")
    op.drop_column("sources", "requires_manual_approval")
    op.drop_column("sources", "ai_training_status")
    op.drop_column("sources", "redistribution_status")
    op.drop_column("sources", "commercial_use_status")
    op.drop_column("sources", "metadata_collection_status")
    op.drop_column("sources", "license_verification_status")
    op.drop_column("sources", "review_notes")
    op.drop_column("sources", "licensing_url")
    op.drop_column("sources", "description")
    op.drop_column("sources", "geographic_relevance")
    op.drop_column("sources", "subject_codes")
    op.drop_column("sources", "exam_codes")
    op.drop_column("sources", "authority_level")
    op.drop_column("sources", "category")
    op.drop_column("sources", "canonical_url")
    op.drop_constraint(
        op.f("fk_resource_records_last_run_id_discovery_runs"),
        "resource_records",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_resource_records_possible_duplicate_of_id_resource_records"),
        "resource_records",
        type_="foreignkey",
    )
    op.drop_index(
        "uq_resource_records_external_id",
        table_name="resource_records",
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )
    op.drop_index(op.f("ix_resource_records_title_fingerprint"), table_name="resource_records")
    op.drop_index(
        "ix_resource_records_subject_codes", table_name="resource_records", postgresql_using="gin"
    )
    op.drop_index("ix_resource_records_source_last_seen", table_name="resource_records")
    op.drop_index(
        op.f("ix_resource_records_possible_duplicate_of_id"), table_name="resource_records"
    )
    op.drop_index(op.f("ix_resource_records_last_run_id"), table_name="resource_records")
    op.drop_index(
        "ix_resource_records_exam_codes", table_name="resource_records", postgresql_using="gin"
    )
    op.drop_column("resource_records", "rights_expires_at")
    op.drop_column("resource_records", "public_display_status")
    op.drop_column("resource_records", "derivative_works_status")
    op.drop_column("resource_records", "storage_status")
    op.drop_column("resource_records", "internal_processing_status")
    op.drop_column("resource_records", "download_status")
    op.drop_column("resource_records", "metadata_discovery_status")
    op.drop_column("resource_records", "classification_confidence")
    op.drop_column("resource_records", "subject_codes")
    op.drop_column("resource_records", "exam_codes")
    op.drop_column("resource_records", "possible_duplicate_of_id")
    op.drop_column("resource_records", "metadata_fingerprint")
    op.drop_column("resource_records", "title_fingerprint")
    op.drop_column("resource_records", "declared_license")
    op.drop_column("resource_records", "content_type")
    op.drop_column("resource_records", "http_last_modified")
    op.drop_column("resource_records", "http_etag")
    op.drop_column("resource_records", "http_status")
    op.drop_column("resource_records", "last_run_id")
    op.drop_column("resource_records", "missing_since")
    op.drop_column("resource_records", "last_seen_at")
    op.drop_column("resource_records", "first_seen_at")
    op.drop_column("resource_records", "discovery_method")
    op.drop_column("resource_records", "external_id")
    op.drop_column("resource_records", "final_url")
    op.drop_column("resource_records", "discovered_url")
    op.drop_column("resource_records", "description")
    op.drop_index(op.f("ix_permission_changes_source_id"), table_name="permission_changes")
    op.drop_index(op.f("ix_permission_changes_resource_id"), table_name="permission_changes")
    op.drop_table("permission_changes")
    op.drop_index(op.f("ix_resource_snapshots_run_id"), table_name="resource_snapshots")
    op.drop_index(op.f("ix_resource_snapshots_resource_id"), table_name="resource_snapshots")
    op.drop_table("resource_snapshots")
    op.drop_index(
        op.f("ix_resource_classifications_resource_id"), table_name="resource_classifications"
    )
    op.drop_index(
        "ix_resource_classifications_dimension_value", table_name="resource_classifications"
    )
    op.drop_table("resource_classifications")
    op.drop_index(op.f("ix_license_evidence_source_id"), table_name="license_evidence")
    op.drop_index(op.f("ix_license_evidence_resource_id"), table_name="license_evidence")
    op.drop_table("license_evidence")
    op.drop_index("ix_change_events_status_created", table_name="change_events")
    op.drop_index(op.f("ix_change_events_source_id"), table_name="change_events")
    op.drop_index(op.f("ix_change_events_run_id"), table_name="change_events")
    op.drop_index(op.f("ix_change_events_resource_id"), table_name="change_events")
    op.drop_table("change_events")
    op.drop_index(op.f("ix_discovery_events_run_id"), table_name="discovery_events")
    op.drop_table("discovery_events")
    op.drop_index(op.f("ix_discovery_runs_status"), table_name="discovery_runs")
    op.drop_index("ix_discovery_runs_source_started", table_name="discovery_runs")
    op.drop_index(op.f("ix_discovery_runs_source_id"), table_name="discovery_runs")
    op.drop_index(op.f("ix_discovery_runs_job_id"), table_name="discovery_runs")
    op.drop_table("discovery_runs")
    op.drop_index(
        "uq_discovery_jobs_active_per_source",
        table_name="discovery_jobs",
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_index("ix_discovery_jobs_status_due", table_name="discovery_jobs")
    op.drop_index(op.f("ix_discovery_jobs_source_id"), table_name="discovery_jobs")
    op.drop_table("discovery_jobs")
    op.drop_table("admin_api_tokens")
    # ### end Alembic commands ###
