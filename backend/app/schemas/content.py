"""Question-bank schemas for the administrative API (authoring and review)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ContentStatus, PracticeContentOrigin, QuestionType, StudyLanguage
from app.models.exam import SLUG_PATTERN

Slug = Annotated[str, Field(pattern=SLUG_PATTERN, max_length=80)]
Label = Annotated[str, Field(min_length=1, max_length=120)]


class OptionIn(BaseModel):
    key: Annotated[str, Field(pattern=r"^[A-Z0-9]{1,3}$")]
    text: Annotated[str, Field(min_length=1, max_length=2000)]


class QuestionIn(BaseModel):
    """A question as an author writes it. Origin is mandatory and shown to learners."""

    question_type: QuestionType
    prompt: Annotated[str, Field(min_length=1, max_length=5000)]
    answer_spec: dict[str, Any]
    origin: PracticeContentOrigin
    options: Annotated[list[OptionIn], Field(max_length=26)] = []
    explanation: Annotated[str | None, Field(max_length=5000)] = None
    difficulty: Annotated[int, Field(ge=1, le=5)] = 3
    points: Annotated[int, Field(ge=1, le=100)] = 1
    language: StudyLanguage = StudyLanguage.EN
    exam_slug: Slug | None = None
    subject_slug: Slug | None = None
    topic_slug: Slug | None = None
    section_slug: Slug | None = None
    passage_id: uuid.UUID | None = None
    source_resource_id: uuid.UUID | None = None
    source_reference: Annotated[str | None, Field(max_length=300)] = None
    ai_model: Label | None = None
    ai_prompt_version: Annotated[str | None, Field(min_length=1, max_length=60)] = None


class PassageIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=300)]
    body: Annotated[str, Field(min_length=1, max_length=20000)]
    origin: PracticeContentOrigin
    language: StudyLanguage = StudyLanguage.EN
    source_resource_id: uuid.UUID | None = None
    source_reference: Annotated[str | None, Field(max_length=300)] = None
    ai_model: Label | None = None
    ai_prompt_version: Annotated[str | None, Field(min_length=1, max_length=60)] = None


class ContentReview(BaseModel):
    approve: bool
    notes: Annotated[str | None, Field(max_length=2000)] = None


class OptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    text: str
    position: int


class _Reviewed(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    language: StudyLanguage
    origin: PracticeContentOrigin
    source_resource_id: uuid.UUID | None
    source_reference: str | None
    ai_model: str | None
    ai_prompt_version: str | None
    status: ContentStatus
    created_by: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_notes: str | None
    created_at: datetime
    updated_at: datetime


class PassageOut(_Reviewed):
    title: str
    body: str


class QuestionOut(_Reviewed):
    question_type: QuestionType
    prompt: str
    answer_spec: dict[str, Any]
    explanation: str | None
    difficulty: int
    points: int
    exam_id: uuid.UUID | None
    subject_id: uuid.UUID | None
    topic_id: uuid.UUID | None
    section_slug: str | None
    passage_id: uuid.UUID | None
    version: int
    supersedes_id: uuid.UUID | None
    options: list[OptionOut]
