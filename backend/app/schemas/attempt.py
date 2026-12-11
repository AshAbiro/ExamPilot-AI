"""Learner attempt schemas. Answer keys appear only in ``feedback``, once revealed."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Final

from pydantic import BaseModel, Field, JsonValue

from app.models.enums import (
    AttemptMode,
    AttemptStatus,
    PracticeContentOrigin,
    QuestionType,
    StudyLanguage,
)
from app.models.exam import SLUG_PATTERN

SCORE_NOTICE: Final = (
    "Practice score on ExamPilot questions. It is not an official exam score or band."
)

Slug = Annotated[str, Field(pattern=SLUG_PATTERN, max_length=80)]


class AttemptCreate(BaseModel):
    mode: AttemptMode
    question_count: Annotated[int, Field(ge=1, le=200)] = 10
    exam_slug: Slug | None = None
    subject_slug: Slug | None = None
    section_slug: Slug | None = None
    duration_minutes: Annotated[int | None, Field(ge=1, le=300)] = None
    question_type: QuestionType | None = None
    review_only: bool = Field(
        default=False, description="Only questions due in the learner's mistake review."
    )


class AnswerRequest(BaseModel):
    """The learner's answer; its shape depends on the question type (null clears it)."""

    response: JsonValue = None


class OptionView(BaseModel):
    key: str
    text: str


class PassageView(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    origin: PracticeContentOrigin


class Feedback(BaseModel):
    score_fraction: Decimal
    points_awarded: Decimal
    correct: bool
    answer_key: dict[str, Any]
    explanation: str | None


class ItemView(BaseModel):
    position: int
    question_id: uuid.UUID
    question_type: QuestionType
    prompt: str
    options: list[OptionView]
    match_items: list[str] = Field(
        default_factory=list[str],
        description="For matching questions: the item labels to match (never their answers).",
    )
    points: int
    language: StudyLanguage
    origin: PracticeContentOrigin
    passage_id: uuid.UUID | None
    response: JsonValue
    answered_at: datetime | None
    locked: bool
    feedback: Feedback | None


class AttemptSummary(BaseModel):
    id: uuid.UUID
    mode: AttemptMode
    status: AttemptStatus
    question_count: int
    max_points: int
    started_at: datetime
    deadline_at: datetime | None
    submitted_at: datetime | None
    auto_submitted: bool
    answered_count: int
    score_points: Decimal | None
    correct_count: int | None
    score_notice: str = SCORE_NOTICE


class AttemptView(AttemptSummary):
    passages: list[PassageView]
    items: list[ItemView]
