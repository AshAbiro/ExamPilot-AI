"""Writing practice (Phase 1.13): reviewed tasks, learner responses, reviewer feedback.

Tasks follow the question bank's rules: four-eyes approval, recorded
provenance, and a rights gate for resource-derived text. Feedback is written
by human reviewers; an optional band is labelled as the reviewer's estimate.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.content import ORIGIN_CHECKS, REVIEW_CHECKS
from app.models.enums import (
    ContentStatus,
    PracticeContentOrigin,
    StudyLanguage,
    WritingSubmissionStatus,
)

MAX_TEXT_CHARS = 20_000


class WritingTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "writing_tasks"
    __table_args__ = (
        CheckConstraint(REVIEW_CHECKS, name="approved_requires_independent_review"),
        CheckConstraint(ORIGIN_CHECKS, name="origin_provenance"),
        CheckConstraint("length(btrim(title)) > 0", name="title_present"),
        CheckConstraint("length(btrim(prompt)) > 0", name="prompt_present"),
        CheckConstraint(
            "min_words IS NULL OR min_words BETWEEN 1 AND 2000", name="min_words_range"
        ),
        CheckConstraint(
            "suggested_minutes IS NULL OR suggested_minutes BETWEEN 1 AND 240",
            name="suggested_minutes_range",
        ),
        Index("ix_writing_tasks_listing", "status", "exam_id"),
    )

    exam_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("exams.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    prompt: Mapped[str] = mapped_column(Text)
    min_words: Mapped[int | None] = mapped_column(Integer)
    suggested_minutes: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[StudyLanguage] = mapped_column(
        str_enum(StudyLanguage, "writing_task_language"), server_default=StudyLanguage.EN.value
    )
    origin: Mapped[PracticeContentOrigin] = mapped_column(
        str_enum(PracticeContentOrigin, "writing_task_origin")
    )
    source_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resource_records.id", ondelete="RESTRICT"), index=True
    )
    source_reference: Mapped[str | None] = mapped_column(String(300))
    ai_model: Mapped[str | None] = mapped_column(String(120))
    ai_prompt_version: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[ContentStatus] = mapped_column(
        str_enum(ContentStatus, "writing_task_status"), server_default=ContentStatus.DRAFT.value
    )
    created_by: Mapped[str] = mapped_column(String(120))
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)


class WritingSubmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "writing_submissions"
    __table_args__ = (
        CheckConstraint(f"length(body) <= {MAX_TEXT_CHARS}", name="body_length"),
        CheckConstraint("word_count >= 0", name="word_count_nonnegative"),
        CheckConstraint(
            "(status = 'submitted') = (submitted_at IS NOT NULL)", name="submitted_has_time"
        ),
        CheckConstraint("status <> 'submitted' OR word_count > 0", name="submitted_not_empty"),
        Index("ix_writing_submissions_user", "user_id", "started_at"),
        Index("ix_writing_submissions_queue", "status", "submitted_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("writing_tasks.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[WritingSubmissionStatus] = mapped_column(
        str_enum(WritingSubmissionStatus, "writing_submission_status"),
        server_default=WritingSubmissionStatus.DRAFT.value,
    )
    body: Mapped[str] = mapped_column(Text, server_default=text("''"))
    word_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped[WritingTask] = relationship(lazy="joined", innerjoin=True)
    feedback: Mapped[WritingFeedback | None] = relationship(
        back_populates="submission", lazy="selectin", passive_deletes=True
    )


class WritingFeedback(UUIDPrimaryKeyMixin, Base):
    """A human reviewer's feedback on one submitted response. Written once."""

    __tablename__ = "writing_feedback"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(comments) = 'object'", name="comments_object"),
        CheckConstraint("length(btrim(overall)) > 0", name="overall_present"),
        CheckConstraint(
            "estimated_band IS NULL OR (estimated_band BETWEEN 1 AND 9 "
            "AND estimated_band * 2 = floor(estimated_band * 2))",
            name="estimated_band_half_steps",
        ),
    )

    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("writing_submissions.id", ondelete="CASCADE"), unique=True
    )
    reviewer: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    comments: Mapped[dict[str, Any]] = mapped_column(JSONB)
    overall: Mapped[str] = mapped_column(Text)
    estimated_band: Mapped[Decimal | None] = mapped_column(Numeric(2, 1))

    submission: Mapped[WritingSubmission] = relationship(back_populates="feedback")
