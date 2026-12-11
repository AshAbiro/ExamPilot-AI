"""Study plan: mistake review, weak areas and next steps from the learner's own results.

Everything here is derived from submitted attempts; nothing is estimated or
sampled. The rules are deliberately simple and are returned with the plan so
the app can explain each recommendation:

* **Mistake review.** A question enters review when the learner scores less
  than full marks on it (an unanswered question in a submitted attempt
  counts). Each later full-marks result pushes the next review further out
  (``REVIEW_INTERVALS_DAYS``); a mistake resets it. After
  ``MASTERED_STREAK`` full-marks results in a row it leaves the queue.
  Questions no longer approved (retired or replaced) are dropped.
* **Weak areas.** A question type or subject with at least
  ``WEAK_MIN_QUESTIONS`` scored questions and accuracy below
  ``WEAK_BELOW_PERCENT``.
* **Streak.** Consecutive days, ending today or yesterday in the learner's
  local time, with at least one answered question in a submitted attempt.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import User, UserProfile
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Question
from app.models.enums import AttemptStatus, ContentStatus
from app.models.exam import Subject
from app.services.progress_service import aggregate, percent

REVIEW_INTERVALS_DAYS: Final = (0, 1, 3)
MASTERED_STREAK: Final = len(REVIEW_INTERVALS_DAYS)
WEAK_MIN_QUESTIONS: Final = 5
WEAK_BELOW_PERCENT: Final = Decimal(60)
REVIEW_BATCH: Final = 20
WEAK_PRACTICE_BATCH: Final = 10
DIAGNOSTIC_BATCH: Final = 20
STREAK_LOOKBACK_DAYS: Final = 400


@dataclass(frozen=True, slots=True)
class ReviewState:
    question_id: uuid.UUID
    streak: int
    due_at: datetime


@dataclass(frozen=True, slots=True)
class WeakArea:
    kind: str  # "question_type" | "subject"
    key: str
    label: str | None
    questions: int
    accuracy_percent: Decimal


@dataclass(frozen=True, slots=True)
class Recommendation:
    kind: str  # "review" | "weak_question_type" | "weak_subject" | "diagnostic"
    question_count: int
    key: str | None = None
    label: str | None = None
    accuracy_percent: Decimal | None = None
    questions: int | None = None


@dataclass(slots=True)
class StudyPlan:
    review_due: int
    review_scheduled: int
    next_review_at: datetime | None
    answered_today: int
    streak_days: int
    days_to_exam: int | None
    weak_areas: list[WeakArea] = field(default_factory=list[WeakArea])
    recommendations: list[Recommendation] = field(default_factory=list[Recommendation])


def review_states(session: Session, user: User) -> list[ReviewState]:
    """Review schedule of every question the learner has ever missed and not yet mastered."""
    rows = session.execute(
        select(AttemptItem.question_id, Attempt.submitted_at, AttemptItem.score_fraction)
        .join(Attempt, Attempt.id == AttemptItem.attempt_id)
        .join(Question, Question.id == AttemptItem.question_id)
        .where(
            Attempt.user_id == user.id,
            Attempt.status == AttemptStatus.SUBMITTED,
            Question.status == ContentStatus.APPROVED,
        )
        .order_by(AttemptItem.question_id, Attempt.submitted_at, AttemptItem.id)
    )
    history: dict[uuid.UUID, list[tuple[datetime, bool]]] = defaultdict(list)
    for question_id, submitted_at, fraction in rows:
        if submitted_at is None:  # impossible for submitted attempts (DB check)
            continue
        history[question_id].append((submitted_at, fraction == 1))
    states: list[ReviewState] = []
    for question_id, results in history.items():
        if all(correct for _, correct in results):
            continue  # never missed: nothing to review
        streak = 0
        for _, correct in reversed(results):
            if not correct:
                break
            streak += 1
        if streak >= MASTERED_STREAK:
            continue
        last_at = results[-1][0]
        due_at = last_at + timedelta(days=REVIEW_INTERVALS_DAYS[streak])
        states.append(ReviewState(question_id, streak, due_at))
    return states


def due_review_ids(session: Session, user: User, now: datetime) -> list[uuid.UUID]:
    """Questions due for review now, most overdue first."""
    due = [s for s in review_states(session, user) if s.due_at <= now]
    due.sort(key=lambda s: (s.due_at, s.question_id))
    return [s.question_id for s in due]


def _weak_areas(session: Session, user: User) -> list[WeakArea]:
    areas: list[WeakArea] = []
    for question_type, earned, available, count in aggregate(session, user, Question.question_type):
        accuracy = percent(earned, available)
        if count >= WEAK_MIN_QUESTIONS and accuracy is not None and accuracy < WEAK_BELOW_PERCENT:
            areas.append(WeakArea("question_type", question_type.value, None, count, accuracy))
    for slug, name, earned, available, count in aggregate(
        session, user, Subject.slug, Subject.name, by_subject=True
    ):
        accuracy = percent(earned, available)
        if count >= WEAK_MIN_QUESTIONS and accuracy is not None and accuracy < WEAK_BELOW_PERCENT:
            areas.append(WeakArea("subject", slug, name, count, accuracy))
    areas.sort(key=lambda a: (a.accuracy_percent, a.kind, a.key))
    return areas


def _activity(session: Session, user: User, now: datetime, offset: timedelta) -> tuple[int, int]:
    """(questions answered today, streak in days), in the learner's local time."""
    rows = session.execute(
        select(Attempt.submitted_at, func.count(AttemptItem.id))
        .join(AttemptItem, AttemptItem.attempt_id == Attempt.id)
        .where(
            Attempt.user_id == user.id,
            Attempt.status == AttemptStatus.SUBMITTED,
            Attempt.submitted_at >= now - timedelta(days=STREAK_LOOKBACK_DAYS),
            AttemptItem.response.is_not(None),
        )
        .group_by(Attempt.id, Attempt.submitted_at)
    )
    per_day: dict[date, int] = defaultdict(int)
    for submitted_at, answered in rows:
        if submitted_at is None:
            continue
        per_day[(submitted_at.astimezone(UTC) + offset).date()] += answered
    today = (now.astimezone(UTC) + offset).date()
    day = today if per_day.get(today) else today - timedelta(days=1)
    streak = 0
    while per_day.get(day):
        streak += 1
        day -= timedelta(days=1)
    return per_day.get(today, 0), streak


def study_plan(
    session: Session, user: User, *, utc_offset_minutes: int = 0, now: datetime | None = None
) -> StudyPlan:
    now = now or datetime.now(UTC)
    offset = timedelta(minutes=utc_offset_minutes)
    states = review_states(session, user)
    due = [s for s in states if s.due_at <= now]
    upcoming = [s.due_at for s in states if s.due_at > now]
    answered_today, streak = _activity(session, user, now, offset)
    profile = session.get(UserProfile, user.id)
    days_to_exam = None
    if profile is not None and profile.target_exam_date is not None:
        days_to_exam = (profile.target_exam_date - (now.astimezone(UTC) + offset).date()).days

    plan = StudyPlan(
        review_due=len(due),
        review_scheduled=len(states),
        next_review_at=min(upcoming) if upcoming else None,
        answered_today=answered_today,
        streak_days=streak,
        days_to_exam=days_to_exam,
        weak_areas=_weak_areas(session, user),
    )
    if due:
        plan.recommendations.append(Recommendation("review", min(len(due), REVIEW_BATCH)))
    for area in plan.weak_areas:
        plan.recommendations.append(
            Recommendation(
                f"weak_{area.kind}",
                WEAK_PRACTICE_BATCH,
                key=area.key,
                label=area.label,
                accuracy_percent=area.accuracy_percent,
                questions=area.questions,
            )
        )
    has_results = session.scalar(
        select(func.count())
        .select_from(Attempt)
        .where(Attempt.user_id == user.id, Attempt.status == AttemptStatus.SUBMITTED)
    )
    if not has_results:
        plan.recommendations.append(Recommendation("diagnostic", DIAGNOSTIC_BATCH))
    return plan


__all__ = [
    "MASTERED_STREAK",
    "REVIEW_INTERVALS_DAYS",
    "WEAK_BELOW_PERCENT",
    "WEAK_MIN_QUESTIONS",
    "StudyPlan",
    "due_review_ids",
    "review_states",
    "study_plan",
]
