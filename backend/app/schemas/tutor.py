"""AI tutor request and response bodies."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.services.tutor_service import MAX_LEARNER_QUESTION


class TutorAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str | None, Field(max_length=MAX_LEARNER_QUESTION)] = None


class TutorStatusOut(BaseModel):
    available: bool
    daily_limit: int
    used_today: int


class TutorAnswerOut(BaseModel):
    text: str
    provider: str
    model: str
    notice: str
    daily_limit: int
    used_today: int
