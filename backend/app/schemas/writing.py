"""Writing practice schemas for learners and reviewers."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ContentStatus,
    PracticeContentOrigin,
    StudyLanguage,
    WritingSubmissionStatus,
)
from app.models.exam import SLUG_PATTERN
from app.models.writing import MAX_TEXT_CHARS

FEEDBACK_NOTICE: Final = (
    "Feedback from an ExamPilot reviewer. Any band shown is the reviewer's estimate, "
    "not an official exam score."
)


class WritingTaskIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=300)]
    prompt: Annotated[str, Field(min_length=1, max_length=10_000)]
    origin: PracticeContentOrigin
    exam_slug: Annotated[str | None, Field(pattern=SLUG_PATTERN, max_length=80)] = None
    min_words: Annotated[int | None, Field(ge=1, le=2000)] = None
    suggested_minutes: Annotated[int | None, Field(ge=1, le=240)] = None
    language: StudyLanguage = StudyLanguage.EN
    source_resource_id: uuid.UUID | None = None
    source_reference: Annotated[str | None, Field(max_length=300)] = None
    ai_model: Annotated[str | None, Field(max_length=120)] = None
    ai_prompt_version: Annotated[str | None, Field(max_length=60)] = None


class WritingTaskOut(BaseModel):
    """What a learner sees of a task."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    prompt: str
    min_words: int | None
    suggested_minutes: int | None
    language: StudyLanguage
    origin: PracticeContentOrigin


class AdminWritingTaskOut(WritingTaskOut):
    status: ContentStatus
    exam_id: uuid.UUID | None
    source_resource_id: uuid.UUID | None
    source_reference: str | None
    ai_model: str | None
    ai_prompt_version: str | None
    created_by: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_notes: str | None


class WritingSave(BaseModel):
    body: Annotated[str, Field(max_length=MAX_TEXT_CHARS)]


class WritingStart(BaseModel):
    task_id: uuid.UUID


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime
    comments: dict[str, str]
    overall: str
    estimated_band: Decimal | None


class WritingSubmissionOut(BaseModel):
    id: uuid.UUID
    task: WritingTaskOut
    status: WritingSubmissionStatus
    body: str
    word_count: int
    started_at: datetime
    submitted_at: datetime | None
    updated_at: datetime
    feedback: FeedbackOut | None
    feedback_notice: str = FEEDBACK_NOTICE


class ReviewQueueItem(BaseModel):
    """A submitted response as reviewers see it: no learner identity."""

    id: uuid.UUID
    task: WritingTaskOut
    body: str
    word_count: int
    submitted_at: datetime | None
    feedback: FeedbackOut | None


class FeedbackIn(BaseModel):
    overall: Annotated[str, Field(min_length=1, max_length=4000)]
    comments: dict[str, Annotated[str, Field(max_length=4000)]] = Field(
        default_factory=dict[str, str],
        description="Optional comments keyed by: content, organisation, vocabulary, grammar.",
    )
    estimated_band: Annotated[Decimal | None, Field(ge=1, le=9, decimal_places=1)] = None
