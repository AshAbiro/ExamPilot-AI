"""Practice content: reading passages, questions and answer options (Phase 1.5).

Rules enforced by the database, independent of the service layer:

* Approved content names a reviewer who is not its author (four-eyes).
* Content derived from a resource points at that resource; AI-generated
  content records the model and prompt version that produced it.
* An approved question is immutable in practice: changes create a new
  version that ``supersedes`` it (at most one successor per version).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import ContentStatus, PracticeContentOrigin, QuestionType, StudyLanguage

_REVIEW_CHECKS = (
    "status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
    "AND reviewed_by <> created_by)"
)
_ORIGIN_CHECKS = (
    "(origin <> 'licensed_resource' OR source_resource_id IS NOT NULL) "
    "AND (origin <> 'ai_generated' OR (ai_model IS NOT NULL AND ai_prompt_version IS NOT NULL))"
)


class Passage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A reading text shared by a group of questions."""

    __tablename__ = "passages"
    __table_args__ = (
        CheckConstraint(_REVIEW_CHECKS, name="approved_requires_independent_review"),
        CheckConstraint(_ORIGIN_CHECKS, name="origin_provenance"),
        CheckConstraint("length(btrim(title)) > 0", name="title_present"),
        CheckConstraint("length(btrim(body)) > 0", name="body_present"),
    )

    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    language: Mapped[StudyLanguage] = mapped_column(
        str_enum(StudyLanguage, "passage_language"), server_default=StudyLanguage.EN.value
    )
    origin: Mapped[PracticeContentOrigin] = mapped_column(
        str_enum(PracticeContentOrigin, "passage_origin")
    )
    source_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    source_reference: Mapped[str | None] = mapped_column(String(300))
    ai_model: Mapped[str | None] = mapped_column(String(120))
    ai_prompt_version: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[ContentStatus] = mapped_column(
        str_enum(ContentStatus, "passage_status"), server_default=ContentStatus.DRAFT.value
    )
    created_by: Mapped[str] = mapped_column(String(120))
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)


class Question(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(_REVIEW_CHECKS, name="approved_requires_independent_review"),
        CheckConstraint(_ORIGIN_CHECKS, name="origin_provenance"),
        CheckConstraint(
            "status <> 'approved' OR (explanation IS NOT NULL AND length(btrim(explanation)) > 0)",
            name="approved_requires_explanation",
        ),
        CheckConstraint("length(btrim(prompt)) > 0", name="prompt_present"),
        CheckConstraint("difficulty BETWEEN 1 AND 5", name="difficulty_range"),
        CheckConstraint("points BETWEEN 1 AND 100", name="points_range"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("jsonb_typeof(answer_spec) = 'object'", name="answer_spec_object"),
        UniqueConstraint("supersedes_id", name="one_successor_per_version"),
        Index("ix_questions_bank_filter", "status", "exam_id", "subject_id", "difficulty"),
    )

    passage_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("passages.id", ondelete="RESTRICT"), index=True
    )
    exam_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exams.id", ondelete="SET NULL"), index=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL")
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("topics.id", ondelete="SET NULL"))
    section_slug: Mapped[str | None] = mapped_column(String(80))
    question_type: Mapped[QuestionType] = mapped_column(str_enum(QuestionType, "question_type"))
    prompt: Mapped[str] = mapped_column(Text)
    # Correct answers; never sent to learners before their answer is final.
    answer_spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    explanation: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[int] = mapped_column(SmallInteger, server_default=text("3"))
    points: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    language: Mapped[StudyLanguage] = mapped_column(
        str_enum(StudyLanguage, "question_language"), server_default=StudyLanguage.EN.value
    )
    origin: Mapped[PracticeContentOrigin] = mapped_column(
        str_enum(PracticeContentOrigin, "question_origin")
    )
    source_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    source_reference: Mapped[str | None] = mapped_column(String(300))
    ai_model: Mapped[str | None] = mapped_column(String(120))
    ai_prompt_version: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[ContentStatus] = mapped_column(
        str_enum(ContentStatus, "question_status"), server_default=ContentStatus.DRAFT.value
    )
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT")
    )
    created_by: Mapped[str] = mapped_column(String(120))
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)

    options: Mapped[list[QuestionOption]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="QuestionOption.position",
        passive_deletes=True,
    )
    passage: Mapped[Passage | None] = relationship()


class QuestionOption(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "question_options"
    __table_args__ = (
        UniqueConstraint("question_id", "key", name="option_key_unique"),
        UniqueConstraint("question_id", "position", name="option_position_unique"),
        CheckConstraint("key ~ '^[A-Z0-9]{1,3}$'", name="key_shape"),
        CheckConstraint("length(btrim(text)) > 0", name="text_present"),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(3))
    text: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger)

    question: Mapped[Question] = relationship(back_populates="options")
