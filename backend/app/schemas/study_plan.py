"""The learner's study plan, derived only from their own submitted attempts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class WeakAreaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    key: str
    label: str | None
    questions: int
    accuracy_percent: Decimal


class RecommendationOut(BaseModel):
    """A next step; ``kind`` says why, and the fields say what attempt to start."""

    model_config = ConfigDict(from_attributes=True)

    kind: str
    question_count: int
    key: str | None
    label: str | None
    accuracy_percent: Decimal | None
    questions: int | None


class PlanRules(BaseModel):
    review_intervals_days: list[int]
    mastered_after_correct_in_a_row: int
    weak_min_questions: int
    weak_below_percent: Decimal


class StudyPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    review_due: int
    review_scheduled: int
    next_review_at: datetime | None
    answered_today: int
    streak_days: int
    days_to_exam: int | None
    weak_areas: list[WeakAreaOut]
    recommendations: list[RecommendationOut]
    rules: PlanRules
