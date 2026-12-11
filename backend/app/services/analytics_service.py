"""Staff analytics computed from real rows only.

Days are UTC calendar days; a day with no activity is reported as zero, never
skipped or filled with estimates. Question statistics only include questions
with enough scored responses to be worth reading.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import cast, func, literal_column, select
from sqlalchemy.orm import Session
from sqlalchemy.types import Date

from app.models.account import User
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Question
from app.models.enums import AttemptStatus, ContentStatus, UserStatus
from app.services.progress_service import percent

DAILY_WINDOW_DAYS: Final = 30
PROMPT_PREVIEW: Final = 120


@dataclass(slots=True)
class DailyRow:
    day: date
    registrations: int = 0
    attempts_submitted: int = 0
    questions_answered: int = 0


@dataclass(slots=True)
class Overview:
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
    daily: list[DailyRow] = field(default_factory=list[DailyRow])


@dataclass(frozen=True, slots=True)
class QuestionStat:
    question_id: uuid.UUID
    question_type: str
    prompt_preview: str
    responses: int
    mean_score_percent: Decimal | None
    unanswered_percent: Decimal | None


def _utc_day(column: Any) -> Any:
    # A literal (not a bind parameter) so SELECT and GROUP BY render the same expression.
    return cast(func.timezone(literal_column("'UTC'"), column), Date)


def _count(session: Session, query: Any) -> int:
    return session.scalar(query) or 0


def _active_since(session: Session, since: datetime) -> int:
    return _count(
        session,
        select(func.count(func.distinct(Attempt.user_id))).where(Attempt.started_at >= since),
    )


def overview(session: Session, *, now: datetime | None = None) -> Overview:
    now = now or datetime.now(UTC)
    first_day = now.date() - timedelta(days=DAILY_WINDOW_DAYS - 1)
    window_start = datetime.combine(first_day, datetime.min.time(), tzinfo=UTC)

    by_mode = {
        mode.value: count
        for mode, count in session.execute(
            select(Attempt.mode, func.count())
            .where(Attempt.status == AttemptStatus.SUBMITTED)
            .group_by(Attempt.mode)
        )
    }
    by_status = {
        status.value: count
        for status, count in session.execute(
            select(Question.status, func.count()).group_by(Question.status)
        )
    }
    earned, available = session.execute(
        select(
            func.sum(AttemptItem.score_fraction * AttemptItem.points), func.sum(AttemptItem.points)
        )
        .join(Attempt, Attempt.id == AttemptItem.attempt_id)
        .where(Attempt.status == AttemptStatus.SUBMITTED)
    ).one()

    days = {
        first_day + timedelta(days=n): DailyRow(first_day + timedelta(days=n))
        for n in range(DAILY_WINDOW_DAYS)
    }
    for day, count in session.execute(
        select(_utc_day(User.created_at), func.count())
        .where(User.created_at >= window_start)
        .group_by(_utc_day(User.created_at))
    ):
        if day in days:
            days[day].registrations = count
    for day, count in session.execute(
        select(_utc_day(Attempt.submitted_at), func.count())
        .where(Attempt.status == AttemptStatus.SUBMITTED, Attempt.submitted_at >= window_start)
        .group_by(_utc_day(Attempt.submitted_at))
    ):
        if day in days:
            days[day].attempts_submitted = count
    for day, count in session.execute(
        select(_utc_day(Attempt.submitted_at), func.count(AttemptItem.id))
        .join(AttemptItem, AttemptItem.attempt_id == Attempt.id)
        .where(
            Attempt.status == AttemptStatus.SUBMITTED,
            Attempt.submitted_at >= window_start,
            AttemptItem.response.is_not(None),
        )
        .group_by(_utc_day(Attempt.submitted_at))
    ):
        if day in days:
            days[day].questions_answered = count

    return Overview(
        learners_total=_count(session, select(func.count()).select_from(User)),
        learners_disabled=_count(
            session, select(func.count()).where(User.status == UserStatus.DISABLED)
        ),
        learners_new_30_days=_count(
            session, select(func.count()).where(User.created_at >= now - timedelta(days=30))
        ),
        learners_active_7_days=_active_since(session, now - timedelta(days=7)),
        learners_active_30_days=_active_since(session, now - timedelta(days=30)),
        attempts_started=_count(session, select(func.count()).select_from(Attempt)),
        attempts_submitted=sum(by_mode.values()),
        attempts_auto_submitted=_count(
            session,
            select(func.count()).where(
                Attempt.status == AttemptStatus.SUBMITTED, Attempt.auto_submitted.is_(True)
            ),
        ),
        submitted_by_mode=by_mode,
        questions_by_status=by_status,
        accuracy_percent=percent(earned, available),
        daily=[days[d] for d in sorted(days)],
    )


def question_stats(session: Session, *, min_responses: int, limit: int) -> list[QuestionStat]:
    """Approved questions with at least ``min_responses`` scored responses, hardest first.

    A very low mean score can mean a hard question or a wrong answer key; a
    reviewer should check before drawing conclusions.
    """
    responses = func.count(AttemptItem.id)
    mean = func.avg(AttemptItem.score_fraction)
    unanswered = func.count(AttemptItem.id).filter(AttemptItem.response.is_(None))
    rows = session.execute(
        select(Question.id, Question.question_type, Question.prompt, responses, mean, unanswered)
        .join(AttemptItem, AttemptItem.question_id == Question.id)
        .join(Attempt, Attempt.id == AttemptItem.attempt_id)
        .where(Attempt.status == AttemptStatus.SUBMITTED, Question.status == ContentStatus.APPROVED)
        .group_by(Question.id, Question.question_type, Question.prompt)
        .having(responses >= min_responses)
        .order_by(mean, Question.id)
        .limit(limit)
    )
    stats: list[QuestionStat] = []
    for question_id, question_type, prompt, count, mean_fraction, blank in rows:
        stats.append(
            QuestionStat(
                question_id=question_id,
                question_type=question_type.value,
                prompt_preview=prompt[:PROMPT_PREVIEW],
                responses=count,
                mean_score_percent=percent(mean_fraction, 1),
                unanswered_percent=percent(Decimal(blank), count),
            )
        )
    return stats
