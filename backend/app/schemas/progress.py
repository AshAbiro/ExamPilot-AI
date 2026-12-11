"""Learner progress, computed from the learner's own submitted attempts."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import AttemptMode


class AccuracyRow(BaseModel):
    key: str
    label: str | None
    questions: int
    accuracy_percent: Decimal | None


class RecentAttempt(BaseModel):
    id: uuid.UUID
    mode: AttemptMode
    submitted_at: datetime | None
    score_points: Decimal | None
    max_points: int
    score_percent: Decimal | None


class ProgressOut(BaseModel):
    """Practice results only; not an estimate of an official exam score."""

    submitted_attempts: int
    unfinished_attempts: int
    answered_questions: int
    accuracy_percent: Decimal | None
    by_question_type: list[AccuracyRow]
    by_subject: list[AccuracyRow]
    recent: list[RecentAttempt]
