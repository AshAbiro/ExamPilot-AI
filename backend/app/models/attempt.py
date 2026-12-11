"""Learner attempts at sets of approved questions (Phase 1.10, exam engine).

An attempt fixes its questions when it starts. Approved questions are never
edited in place (changes create new versions), so an item's ``question_id``
is a stable snapshot of what the learner saw. Scores are computed on the
server and, once an attempt is submitted, nothing about it changes.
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
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.content import Question
from app.models.enums import AttemptMode, AttemptStatus


class Attempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "attempts"
    __table_args__ = (
        CheckConstraint(
            "(mode IN ('timed', 'mock')) = (deadline_at IS NOT NULL)", name="deadline_matches_mode"
        ),
        CheckConstraint(
            "(status = 'submitted') = (submitted_at IS NOT NULL AND score_points IS NOT NULL)",
            name="submitted_has_score",
        ),
        CheckConstraint("question_count BETWEEN 1 AND 200", name="question_count_range"),
        CheckConstraint("max_points >= 1", name="max_points_positive"),
        CheckConstraint(
            "score_points IS NULL OR score_points BETWEEN 0 AND max_points", name="score_in_range"
        ),
        Index("ix_attempts_user_started", "user_id", "started_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mode: Mapped[AttemptMode] = mapped_column(str_enum(AttemptMode, "attempt_mode"))
    status: Mapped[AttemptStatus] = mapped_column(
        str_enum(AttemptStatus, "attempt_status"), server_default=AttemptStatus.IN_PROGRESS.value
    )
    exam_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("exams.id", ondelete="SET NULL"))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL")
    )
    section_slug: Mapped[str | None] = mapped_column(String(80))
    question_count: Mapped[int] = mapped_column(SmallInteger)
    max_points: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_submitted: Mapped[bool] = mapped_column(default=False, server_default="false")
    score_points: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    correct_count: Mapped[int | None] = mapped_column(SmallInteger)

    items: Mapped[list[AttemptItem]] = relationship(
        back_populates="attempt",
        cascade="all, delete-orphan",
        order_by="AttemptItem.position",
    )


class AttemptItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "attempt_items"
    __table_args__ = (
        UniqueConstraint("attempt_id", "position", name="item_position_unique"),
        UniqueConstraint("attempt_id", "question_id", name="item_question_unique"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint(
            "score_fraction IS NULL OR score_fraction BETWEEN 0 AND 1", name="fraction_range"
        ),
        CheckConstraint(
            "(locked_at IS NULL) OR (score_fraction IS NOT NULL)", name="locked_scored"
        ),
    )

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("attempts.id", ondelete="CASCADE"), index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), index=True
    )
    position: Mapped[int] = mapped_column(SmallInteger)
    points: Mapped[int] = mapped_column(Integer)
    # none_as_null: a cleared answer is SQL NULL, so "answered" queries can use IS NOT NULL.
    response: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    score_fraction: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))

    attempt: Mapped[Attempt] = relationship(back_populates="items")
    question: Mapped[Question] = relationship(lazy="joined")
