"""Registry import: correctness, idempotency and preservation of curated state."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import (
    CrawlPolicy,
    LinkCheckStatus,
    PermissionStatus,
    RecordOrigin,
    ReviewStatus,
    SourceCategory,
)
from app.models.exam import Exam, ExamSection, Subject
from app.models.resource import ResourceLicense, ResourceRecord, Source
from app.services.registry_import import (
    ImportReport,
    SeedFileError,
    import_exam_registry,
    import_sources,
    seed_development_data,
)

# Phase 1.2 grew the registry from 21 to 120 candidate sources (sources.yaml).
REGISTERED_SOURCES = 120


def _count(session: Session, model: type[object]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]


def test_seed_counts(db_session: Session) -> None:
    report = seed_development_data(db_session)
    assert report.created == {
        "licenses": 13,
        "subjects": 8,
        "exams": 8,
        "sources": REGISTERED_SOURCES,
        "resources": 4,
    }
    assert _count(db_session, ExamSection) == 8


def test_seed_is_idempotent(db_session: Session) -> None:
    seed_development_data(db_session)
    second = seed_development_data(db_session)
    assert second.created == {}
    assert second.updated == {}
    assert sum(second.unchanged.values()) == 13 + 8 + 8 + REGISTERED_SOURCES + 4


def test_all_imported_sources_start_unapproved(db_session: Session) -> None:
    seed_development_data(db_session)
    sources = db_session.scalars(select(Source)).all()
    assert len(sources) == REGISTERED_SOURCES
    assert all(s.review_status is ReviewStatus.DISCOVERED for s in sources)
    assert not any(s.acquisition_allowed for s in sources)
    assert all(s.record_origin is RecordOrigin.DEVELOPMENT_SEED for s in sources)
    # Importing never switches discovery on or grants any right.
    assert not any(s.discovery_enabled for s in sources)
    for source in sources:
        for column in (
            "metadata_collection_status",
            "commercial_use_status",
            "redistribution_status",
            "ai_training_status",
        ):
            assert getattr(source, column) is PermissionStatus.UNKNOWN, (source.slug, column)
    commercial = [s for s in sources if s.category is SourceCategory.COMMERCIAL_PLATFORM]
    assert commercial
    assert all(s.crawl_policy is CrawlPolicy.NONE and not s.discovery_config for s in commercial)


def test_reimport_never_overrides_curated_review_state(db_session: Session) -> None:
    seed_development_data(db_session)
    source = db_session.scalars(select(Source).where(Source.slug == "project-gutenberg")).one()
    source.review_status = ReviewStatus.APPROVED
    source.acquisition_allowed = True
    resource = db_session.scalars(select(ResourceRecord)).first()
    assert resource is not None
    resource.verification_status = ReviewStatus.RESTRICTED
    resource.review_notes = "Restricted by reviewer"
    db_session.flush()

    seed_development_data(db_session)
    db_session.refresh(source)
    db_session.refresh(resource)
    assert source.review_status is ReviewStatus.APPROVED
    assert source.acquisition_allowed is True
    assert resource.verification_status is ReviewStatus.RESTRICTED
    assert resource.review_notes == "Restricted by reviewer"


def test_license_reference_data(db_session: Session) -> None:
    seed_development_data(db_session)
    unknown = db_session.scalars(
        select(ResourceLicense).where(ResourceLicense.identifier == "UNKNOWN")
    ).one()
    assert (unknown.commercial_use, unknown.redistribution, unknown.ai_training) == (
        "unknown",
        "unknown",
        "unknown",
    )


def test_subjects_are_shared_and_bilingual(db_session: Session) -> None:
    seed_development_data(db_session)
    english = db_session.scalars(select(Subject).where(Subject.slug == "english-language")).one()
    assert english.name_bn == "ইংরেজি ভাষা"
    assert {e.slug for e in english.exams} == {"ielts-academic", "ielts-general-training"}


def test_link_report_updates_link_status(db_session: Session, tmp_path: Path) -> None:
    report_file = tmp_path / "links.json"
    report_file.write_text(
        json.dumps(
            [
                {
                    "slug": "openslr",
                    "status": "reachable",
                    "checked_at": "2026-12-10T10:00:00+00:00",
                }
            ]
        ),
        encoding="utf-8",
    )
    import_sources(db_session, ImportReport(), link_report=report_file)
    source = db_session.scalars(select(Source).where(Source.slug == "openslr")).one()
    assert source.link_check_status is LinkCheckStatus.REACHABLE
    assert source.link_last_checked_at is not None


def test_invalid_seed_file_is_rejected_without_writes(db_session: Session, tmp_path: Path) -> None:
    bad = tmp_path / "exams.yaml"
    bad.write_text(
        "schema_version: 1\nsubjects: []\nexams:\n  - slug: x\n    unexpected_field: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(SeedFileError):
        import_exam_registry(db_session, bad, ImportReport())
    assert _count(db_session, Exam) == 0


def test_two_current_versions_in_seed_rejected(db_session: Session, tmp_path: Path) -> None:
    bad = tmp_path / "exams.yaml"
    bad.write_text(
        """schema_version: 1
subjects: []
exams:
  - slug: demo-exam
    name: Demo
    family: demo
    provider_name: Demo
    official_website: https://demo.example
    category: custom
    versions:
      - {version_label: a, is_current: true}
      - {version_label: b, is_current: true}
""",
        encoding="utf-8",
    )
    with pytest.raises(SeedFileError, match="more than one current version"):
        import_exam_registry(db_session, bad, ImportReport())
