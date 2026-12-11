"""Learner progress computed from submitted attempts only (no estimates, no samples).

Accuracy is points earned divided by points available, over submitted
attempts. Unfinished attempts are counted but never scored here.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import User
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Question
from app.models.enums import AttemptStatus
from app.models.exam import Subject
from app.schemas.progress import AccuracyRow, ProgressOut, RecentAttempt

RECENT_LIMIT: Final = 10
_PERCENT = Decimal("0.1")


def _percent(earned: Decimal | None, available: int | None) -> Decimal | None:
    if not available or earned is None:
        return None
    return (Decimal(earned) * 100 / available).quantize(_PERCENT, rounding=ROUND_HALF_UP)


def _aggregate(
    session: Session, user: User, *columns: Any, by_subject: bool = False
) -> list[tuple[Any, ...]]:
    """Rows of (*columns, earned points, available points, item count) over submitted items."""
    query = (
        select(
            *columns,
            func.sum(AttemptItem.score_fraction * AttemptItem.points),
            func.sum(AttemptItem.points),
            func.count(AttemptItem.id),
        )
        .select_from(AttemptItem)
        .join(Attempt, Attempt.id == AttemptItem.attempt_id)
        .join(Question, Question.id == AttemptItem.question_id)
        .where(Attempt.user_id == user.id, Attempt.status == AttemptStatus.SUBMITTED)
    )
    if by_subject:
        query = query.join(Subject, Subject.id == Question.subject_id)
    if columns:
        query = query.group_by(*columns).order_by(*columns)
    return [tuple(row) for row in session.execute(query)]


def progress(session: Session, user: User) -> ProgressOut:
    counts: dict[AttemptStatus, int] = {}
    for status, count in session.execute(
        select(Attempt.status, func.count())
        .where(Attempt.user_id == user.id)
        .group_by(Attempt.status)
    ):
        counts[status] = count
    total_earned, total_points, _ = _aggregate(session, user)[0]
    answered = session.scalar(
        select(func.count())
        .select_from(AttemptItem)
        .join(Attempt, Attempt.id == AttemptItem.attempt_id)
        .where(
            Attempt.user_id == user.id,
            Attempt.status == AttemptStatus.SUBMITTED,
            AttemptItem.response.is_not(None),
        )
    )
    type_rows = _aggregate(session, user, Question.question_type)
    by_type = [
        AccuracyRow(
            key=row[0].value,
            label=None,
            questions=row[3],
            accuracy_percent=_percent(row[1], row[2]),
        )
        for row in type_rows
    ]
    subject_rows = _aggregate(session, user, Subject.slug, Subject.name, by_subject=True)
    by_subject = [
        AccuracyRow(
            key=row[0],
            label=row[1],
            questions=row[4],
            accuracy_percent=_percent(row[2], row[3]),
        )
        for row in subject_rows
    ]
    recent = [
        RecentAttempt(
            id=a.id,
            mode=a.mode,
            submitted_at=a.submitted_at,
            score_points=a.score_points,
            max_points=a.max_points,
            score_percent=_percent(a.score_points, a.max_points),
        )
        for a in session.scalars(
            select(Attempt)
            .where(Attempt.user_id == user.id, Attempt.status == AttemptStatus.SUBMITTED)
            .order_by(Attempt.submitted_at.desc(), Attempt.id)
            .limit(RECENT_LIMIT)
        )
    ]
    return ProgressOut(
        submitted_attempts=counts.get(AttemptStatus.SUBMITTED, 0),
        unfinished_attempts=counts.get(AttemptStatus.IN_PROGRESS, 0),
        answered_questions=answered or 0,
        accuracy_percent=_percent(total_earned, total_points),
        by_question_type=by_type,
        by_subject=by_subject,
        recent=recent,
    )
