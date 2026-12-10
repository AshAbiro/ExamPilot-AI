"""Examination registry: exams, versions, sections, subjects and topics."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import (
    AvailabilityStatus,
    ExamCategory,
    MetadataVerificationStatus,
    RecordOrigin,
)

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
_SLUG_CHECK = f"~ '{SLUG_PATTERN}'"

exam_subjects = Table(
    "exam_subjects",
    Base.metadata,
    Column("exam_id", Uuid, ForeignKey("exams.id", ondelete="CASCADE"), primary_key=True),
    Column("subject_id", Uuid, ForeignKey("subjects.id", ondelete="RESTRICT"), primary_key=True),
)


class Exam(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An examination (or exam variant, e.g. IELTS Academic vs General Training)."""

    __tablename__ = "exams"
    __table_args__ = (
        CheckConstraint(f"slug {_SLUG_CHECK}", name="slug_format"),
        CheckConstraint("official_website ~ '^https?://'", name="website_scheme"),
    )

    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    short_name: Mapped[str | None] = mapped_column(String(80))
    # Groups variants of one exam (e.g. "ielts" for Academic and General Training).
    family: Mapped[str] = mapped_column(String(80), index=True)
    provider_name: Mapped[str] = mapped_column(String(300))
    official_website: Mapped[str] = mapped_column(String(500))
    category: Mapped[ExamCategory] = mapped_column(
        str_enum(ExamCategory, "exam_category"), index=True
    )
    description: Mapped[str | None] = mapped_column(Text)
    supported_languages: Mapped[list[str]] = mapped_column(
        ARRAY(String(8)), server_default=text("'{}'::varchar[]")
    )
    verification_status: Mapped[MetadataVerificationStatus] = mapped_column(
        str_enum(MetadataVerificationStatus, "exam_verification_status"),
        default=MetadataVerificationStatus.UNVERIFIED,
        server_default=MetadataVerificationStatus.UNVERIFIED.value,
    )
    verification_notes: Mapped[str | None] = mapped_column(Text)
    availability_status: Mapped[AvailabilityStatus] = mapped_column(
        str_enum(AvailabilityStatus, "exam_availability_status"),
        default=AvailabilityStatus.PLANNED,
        server_default=AvailabilityStatus.PLANNED.value,
    )
    record_origin: Mapped[RecordOrigin] = mapped_column(
        str_enum(RecordOrigin, "exam_record_origin")
    )
    # [{"title": str, "url": str, "retrieved_on": "YYYY-MM-DD"}], validated before insert.
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )

    versions: Mapped[list[ExamVersion]] = relationship(
        back_populates="exam",
        cascade="all, delete-orphan",
        order_by="ExamVersion.version_label",
    )
    subjects: Mapped[list[Subject]] = relationship(
        secondary=exam_subjects, back_populates="exams", order_by="Subject.name"
    )


class ExamVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A dated edition of an exam's format/rules. At most one is current per exam."""

    __tablename__ = "exam_versions"
    __table_args__ = (
        UniqueConstraint("exam_id", "version_label"),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="effective_range",
        ),
        Index(
            "uq_exam_versions_one_current_per_exam",
            "exam_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    exam_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"), index=True
    )
    version_label: Mapped[str] = mapped_column(String(80))
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    verification_status: Mapped[MetadataVerificationStatus] = mapped_column(
        str_enum(MetadataVerificationStatus, "exam_version_verification_status"),
        default=MetadataVerificationStatus.UNVERIFIED,
        server_default=MetadataVerificationStatus.UNVERIFIED.value,
    )
    source_url: Mapped[str | None] = mapped_column(String(1000))
    notes: Mapped[str | None] = mapped_column(Text)

    exam: Mapped[Exam] = relationship(back_populates="versions")
    sections: Mapped[list[ExamSection]] = relationship(
        back_populates="exam_version",
        cascade="all, delete-orphan",
        order_by="ExamSection.position",
    )


class ExamSection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A section of an exam version. Numeric facts stay NULL unless sourced."""

    __tablename__ = "exam_sections"
    __table_args__ = (
        UniqueConstraint("exam_version_id", "slug"),
        UniqueConstraint("exam_version_id", "position"),
        CheckConstraint(f"slug {_SLUG_CHECK}", name="slug_format"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes > 0", name="duration_positive"
        ),
        CheckConstraint(
            "question_count IS NULL OR question_count > 0", name="question_count_positive"
        ),
    )

    exam_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_versions.id", ondelete="CASCADE"), index=True
    )
    slug: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    # Verbatim wording from the source, e.g. "Approximately 30 minutes".
    duration_notes: Mapped[str | None] = mapped_column(String(500))
    question_count: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[MetadataVerificationStatus] = mapped_column(
        str_enum(MetadataVerificationStatus, "exam_section_verification_status"),
        default=MetadataVerificationStatus.UNVERIFIED,
        server_default=MetadataVerificationStatus.UNVERIFIED.value,
    )
    source_url: Mapped[str | None] = mapped_column(String(1000))

    exam_version: Mapped[ExamVersion] = relationship(back_populates="sections")


class Subject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A subject shared across exams (e.g. English language, mathematics)."""

    __tablename__ = "subjects"
    __table_args__ = (CheckConstraint(f"slug {_SLUG_CHECK}", name="slug_format"),)

    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)

    exams: Mapped[list[Exam]] = relationship(secondary=exam_subjects, back_populates="subjects")
    topics: Mapped[list[Topic]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )


class Topic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A topic within a subject; topics may nest via ``parent_topic_id``."""

    __tablename__ = "topics"
    __table_args__ = (
        UniqueConstraint("subject_id", "slug"),
        CheckConstraint(f"slug {_SLUG_CHECK}", name="slug_format"),
        CheckConstraint("parent_topic_id IS NULL OR parent_topic_id <> id", name="not_own_parent"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    parent_topic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    slug: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str | None] = mapped_column(String(200))

    subject: Mapped[Subject] = relationship(back_populates="topics")
