"""Staff views: learner accounts, analytics and the audit trail."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import UserStatus


class LearnerOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    status: UserStatus
    created_at: datetime
    last_login_at: datetime | None
    submitted_attempts: int


class LearnerStatusChange(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    at: datetime
    actor: str
    action: str
    target_type: str
    target_id: str
    detail: dict[str, Any]


class DailyRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    registrations: int
    attempts_submitted: int
    questions_answered: int


class OverviewOut(BaseModel):
    """Counts from real rows; days are UTC and days without activity are zero."""

    model_config = ConfigDict(from_attributes=True)

    learners_total: int
    learners_disabled: int
    learners_new_30_days: int
    learners_active_7_days: int
    learners_active_30_days: int
    attempts_started: int
    attempts_submitted: int
    attempts_auto_submitted: int
    submitted_by_mode: dict[str, int]
    questions_by_status: dict[str, int]
    accuracy_percent: Decimal | None
    daily: list[DailyRowOut]


class QuestionStatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_id: uuid.UUID
    question_type: str
    prompt_preview: str
    responses: int
    mean_score_percent: Decimal | None
    unanswered_percent: Decimal | None
