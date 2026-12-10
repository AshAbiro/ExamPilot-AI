"""Database-level integrity rules: they must hold even if application code is bypassed."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import (
    AcquisitionStatus,
    ContentLanguage,
    ExamCategory,
    LicenseStatus,
    RecordOrigin,
    ResourceCategory,
    ReviewStatus,
)
from app.models.exam import Exam, ExamVersion
from app.models.resource import ResourceLicense, ResourceRecord, Source, VerificationRecord


def _expect_violation(session: Session, action: Callable[[], None]) -> None:
    savepoint = session.begin_nested()
    with pytest.raises((IntegrityError, DBAPIError)):
        action()
        session.flush()
    savepoint.rollback()


def _resource(session: Session, **overrides: object) -> ResourceRecord:
    source = session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    values: dict[str, object] = {
        "title": "Test resource",
        "source_id": source.id,
        "source_url": "https://ielts.org/test-resource",
        "resource_category": ResourceCategory.OTHER,
        "language": ContentLanguage.ENGLISH,
        "record_origin": RecordOrigin.CURATED,
    }
    values.update(overrides)
    return ResourceRecord(**values)


def test_rights_default_to_unknown(seeded_session: Session) -> None:
    record = _resource(seeded_session)
    seeded_session.add(record)
    seeded_session.flush()
    seeded_session.refresh(record)
    assert record.license_status is LicenseStatus.UNKNOWN
    assert record.verification_status is ReviewStatus.DISCOVERED
    assert record.acquisition_status is AcquisitionStatus.NOT_ACQUIRED
    assert record.license_id is None


def test_cannot_approve_without_verified_rights(seeded_session: Session) -> None:
    def approve_unverified() -> None:
        seeded_session.add(_resource(seeded_session, verification_status=ReviewStatus.APPROVED))

    _expect_violation(seeded_session, approve_unverified)

    license_ = seeded_session.scalars(
        select(ResourceLicense).where(ResourceLicense.identifier == "CC-BY-4.0")
    ).one()

    def approve_without_evidence() -> None:
        seeded_session.add(
            _resource(
                seeded_session,
                source_url="https://ielts.org/other",
                verification_status=ReviewStatus.APPROVED,
                license_status=LicenseStatus.VERIFIED,
                license_id=license_.id,
                permission_evidence="   ",
            )
        )

    _expect_violation(seeded_session, approve_without_evidence)


def test_approval_possible_with_verified_rights(seeded_session: Session) -> None:
    license_ = seeded_session.scalars(
        select(ResourceLicense).where(ResourceLicense.identifier == "CC-BY-4.0")
    ).one()
    record = _resource(
        seeded_session,
        verification_status=ReviewStatus.APPROVED,
        license_status=LicenseStatus.VERIFIED,
        license_id=license_.id,
        permission_evidence="CC BY 4.0 notice on the page footer",
    )
    seeded_session.add(record)
    seeded_session.flush()


def test_raw_sql_cannot_bypass_approval_rule(seeded_session: Session) -> None:
    def raw_update() -> None:
        seeded_session.execute(text("UPDATE resource_records SET verification_status = 'approved'"))

    _expect_violation(seeded_session, raw_update)


def test_duplicate_resource_url_rejected(seeded_session: Session) -> None:
    def duplicate() -> None:
        seeded_session.add(
            _resource(
                seeded_session,
                source_url="https://ielts.org/take-a-test/test-types/ielts-academic-test",
            )
        )

    _expect_violation(seeded_session, duplicate)


def test_duplicate_content_checksum_rejected(seeded_session: Session) -> None:
    checksum = "a" * 64
    seeded_session.add(_resource(seeded_session, content_checksum=checksum))
    seeded_session.flush()

    def duplicate() -> None:
        seeded_session.add(
            _resource(seeded_session, source_url="https://ielts.org/b", content_checksum=checksum)
        )

    _expect_violation(seeded_session, duplicate)


@pytest.mark.parametrize("checksum", ["xyz", "A" * 64, "a" * 63])
def test_invalid_checksum_rejected(seeded_session: Session, checksum: str) -> None:
    _expect_violation(
        seeded_session,
        lambda: seeded_session.add(_resource(seeded_session, content_checksum=checksum)),
    )


def test_acquired_requires_checksum(seeded_session: Session) -> None:
    _expect_violation(
        seeded_session,
        lambda: seeded_session.add(
            _resource(seeded_session, acquisition_status=AcquisitionStatus.ACQUIRED)
        ),
    )


def test_source_acquisition_requires_approval(seeded_session: Session) -> None:
    def enable() -> None:
        seeded_session.execute(
            text("UPDATE sources SET acquisition_allowed = true WHERE slug = 'project-gutenberg'")
        )

    _expect_violation(seeded_session, enable)


def test_sources_require_https(seeded_session: Session) -> None:
    def insecure() -> None:
        seeded_session.add(
            Source(
                slug="insecure",
                name="Insecure",
                organization="Org",
                base_url="http://insecure.example/",
                source_type="other",
                record_origin=RecordOrigin.CURATED,
            )
        )

    _expect_violation(seeded_session, insecure)


def test_invalid_enum_value_rejected_by_check_constraint(seeded_session: Session) -> None:
    _expect_violation(
        seeded_session,
        lambda: seeded_session.execute(text("UPDATE exams SET category = 'made_up'")),
    )


@pytest.mark.parametrize("slug", ["Upper", "under_score", "-dash", "dash-", "a--b"])
def test_exam_slug_format_enforced(db_session: Session, slug: str) -> None:
    def insert() -> None:
        db_session.add(
            Exam(
                slug=slug,
                name="X",
                family="x",
                provider_name="P",
                official_website="https://x.example",
                category=ExamCategory.CUSTOM,
                record_origin=RecordOrigin.CURATED,
            )
        )

    _expect_violation(db_session, insert)


def test_only_one_current_version_per_exam(seeded_session: Session) -> None:
    exam = seeded_session.scalars(select(Exam).where(Exam.slug == "ielts-academic")).one()

    def second_current() -> None:
        seeded_session.add(ExamVersion(exam_id=exam.id, version_label="another", is_current=True))

    _expect_violation(seeded_session, second_current)
    seeded_session.add(ExamVersion(exam_id=exam.id, version_label="older", is_current=False))
    seeded_session.flush()


def test_resources_with_audit_history_cannot_be_deleted(seeded_session: Session) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    seeded_session.add(
        VerificationRecord(
            resource_id=record.id,
            reviewer_id="reviewer-1",
            previous_status=ReviewStatus.DISCOVERED,
            new_status=ReviewStatus.PENDING_REVIEW,
            license_status=LicenseStatus.UNKNOWN,
            decision_notes="Queued for review",
        )
    )
    seeded_session.flush()
    _expect_violation(
        seeded_session,
        lambda: seeded_session.execute(
            text("DELETE FROM resource_records WHERE id = :id"), {"id": record.id}
        ),
    )
