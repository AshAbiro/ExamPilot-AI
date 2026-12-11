"""Exam engine: start, answer and submit attempts; all scoring on the server.

Rules:

* Questions come only from the approved bank, are fixed when the attempt
  starts, and are referenced by id (approved versions are immutable).
* Answer keys and explanations are revealed only after submission, except in
  ``practice`` mode, where each answer is checked as it is given and then
  locked so the learner cannot fish for the key by re-answering.
* ``timed`` and ``mock`` attempts have a server-side deadline. Answers after
  it are refused, and the attempt is submitted automatically, as of the
  deadline, the next time it is touched.
* Submitting is idempotent; a submitted attempt never changes.
* Learners only ever see their own attempts (others' are "not found").
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.models.account import User
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Question
from app.models.enums import AttemptMode, AttemptStatus, ContentStatus, QuestionType
from app.models.exam import Exam, Subject
from app.services.answer_rules import score_response
from app.services.study_plan_service import due_review_ids

TIMED_MODES: Final = frozenset({AttemptMode.TIMED, AttemptMode.MOCK})
MAX_OPEN_ATTEMPTS: Final = 20
MAX_QUESTIONS: Final = 200
MAX_DURATION_MINUTES: Final = 300
MAX_RESPONSE_BYTES: Final = 4000
CENT: Final = Decimal("0.01")
_FRACTION = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class AttemptRequest:
    mode: AttemptMode
    question_count: int
    exam_slug: str | None = None
    subject_slug: str | None = None
    section_slug: str | None = None
    duration_minutes: int | None = None
    question_type: QuestionType | None = None
    review_only: bool = False


def _check_request(data: AttemptRequest) -> None:
    if not 1 <= data.question_count <= MAX_QUESTIONS:
        raise InvalidInputError(f"Choose between 1 and {MAX_QUESTIONS} questions.")
    if data.mode in TIMED_MODES:
        if data.duration_minutes is None or not 1 <= data.duration_minutes <= MAX_DURATION_MINUTES:
            raise InvalidInputError(
                f"Timed attempts need a duration from 1 to {MAX_DURATION_MINUTES} minutes."
            )
    elif data.duration_minutes is not None:
        raise InvalidInputError("Only timed and mock attempts have a duration.")


def _lookup(
    session: Session, model: type[Exam] | type[Subject], slug: str | None
) -> uuid.UUID | None:
    if slug is None:
        return None
    found = session.scalar(select(model.id).where(model.slug == slug))
    if found is None:
        raise InvalidInputError(f"Unknown {model.__tablename__[:-1]} '{slug}'.")
    return found


def start_attempt(
    session: Session, user: User, data: AttemptRequest, *, now: datetime | None = None
) -> Attempt:
    now = now or datetime.now(UTC)
    _check_request(data)
    open_count = session.scalar(
        select(func.count())
        .select_from(Attempt)
        .where(Attempt.user_id == user.id, Attempt.status == AttemptStatus.IN_PROGRESS)
    )
    if (open_count or 0) >= MAX_OPEN_ATTEMPTS:
        raise ConflictError("Too many unfinished attempts; submit some before starting more.")
    exam_id = _lookup(session, Exam, data.exam_slug)
    subject_id = _lookup(session, Subject, data.subject_slug)

    query = select(Question).where(Question.status == ContentStatus.APPROVED)
    if exam_id is not None:
        query = query.where(Question.exam_id == exam_id)
    if subject_id is not None:
        query = query.where(Question.subject_id == subject_id)
    if data.section_slug is not None:
        query = query.where(Question.section_slug == data.section_slug)
    if data.question_type is not None:
        query = query.where(Question.question_type == data.question_type)
    if data.review_only:
        due = due_review_ids(session, user, now)
        if not due:
            raise ConflictError("No questions are due for review.", code="nothing_to_review")
        rank = {question_id: i for i, question_id in enumerate(due)}
        matches = list(session.scalars(query.where(Question.id.in_(due))))
        chosen = sorted(matches, key=lambda q: rank[q.id])[: data.question_count]
    else:
        chosen = list(session.scalars(query.order_by(func.random()).limit(data.question_count)))
    if not chosen:
        raise ConflictError("No approved questions match these filters yet.")
    # Keep questions on the same passage together, in authoring order.
    chosen.sort(key=lambda q: (str(q.passage_id or ""), q.created_at, q.id))

    attempt = Attempt(
        user_id=user.id,
        mode=data.mode,
        status=AttemptStatus.IN_PROGRESS,
        exam_id=exam_id,
        subject_id=subject_id,
        section_slug=data.section_slug,
        question_count=len(chosen),
        max_points=sum(q.points for q in chosen),
        started_at=now,
        deadline_at=(
            now + timedelta(minutes=data.duration_minutes or 0)
            if data.mode in TIMED_MODES
            else None
        ),
        items=[
            AttemptItem(question_id=q.id, question=q, position=i, points=q.points)
            for i, q in enumerate(chosen, start=1)
        ],
    )
    session.add(attempt)
    session.flush()
    return attempt


def _owned(session: Session, user: User, attempt_id: uuid.UUID, *, lock: bool) -> Attempt:
    query = select(Attempt).where(Attempt.id == attempt_id, Attempt.user_id == user.id)
    if lock:
        query = query.with_for_update()
    attempt = session.scalar(query)
    if attempt is None:
        raise NotFoundError("Attempt not found.")
    return attempt


def _score_item(item: AttemptItem) -> Decimal:
    if item.response is None:
        return Decimal(0)
    question = item.question
    fraction = score_response(question.question_type, question.answer_spec, item.response).fraction
    return fraction.quantize(_FRACTION, rounding=ROUND_HALF_UP)


def _finalize(attempt: Attempt, *, at: datetime, auto: bool) -> None:
    total = Decimal(0)
    correct = 0
    for item in attempt.items:
        if item.score_fraction is None:
            item.score_fraction = _score_item(item)
        total += item.score_fraction * item.points
        correct += item.score_fraction == 1
    attempt.score_points = total.quantize(CENT, rounding=ROUND_HALF_UP)
    attempt.correct_count = correct
    attempt.submitted_at = at
    attempt.auto_submitted = auto
    attempt.status = AttemptStatus.SUBMITTED


def _expire_if_due(attempt: Attempt, now: datetime) -> bool:
    """Submit an overdue timed attempt as of its deadline. True if it was due."""
    if (
        attempt.status is AttemptStatus.IN_PROGRESS
        and attempt.deadline_at is not None
        and now >= attempt.deadline_at
    ):
        _finalize(attempt, at=attempt.deadline_at, auto=True)
        return True
    return False


def get_attempt(
    session: Session, user: User, attempt_id: uuid.UUID, *, now: datetime | None = None
) -> Attempt:
    attempt = _owned(session, user, attempt_id, lock=True)
    if _expire_if_due(attempt, now or datetime.now(UTC)):
        session.flush()
    return attempt


def answer(
    session: Session,
    user: User,
    attempt_id: uuid.UUID,
    position: int,
    response: object,
    *,
    now: datetime | None = None,
) -> tuple[Attempt, AttemptItem]:
    now = now or datetime.now(UTC)
    attempt = _owned(session, user, attempt_id, lock=True)
    if _expire_if_due(attempt, now):
        session.flush()
        raise ConflictError("Time is up; the attempt was submitted.", code="attempt_expired")
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise ConflictError("This attempt is already submitted.", code="attempt_submitted")
    item = next((i for i in attempt.items if i.position == position), None)
    if item is None:
        raise NotFoundError("There is no question at that position.")
    if item.locked_at is not None:
        raise ConflictError(
            "This answer was already checked and cannot change.", code="answer_locked"
        )
    if response is not None and len(json.dumps(response)) > MAX_RESPONSE_BYTES:
        raise InvalidInputError("The answer is too long.")
    item.response = response
    item.answered_at = now
    if attempt.mode is AttemptMode.PRACTICE and response is not None:
        item.score_fraction = _score_item(item)
        item.locked_at = now
    session.flush()
    return attempt, item


def submit(
    session: Session, user: User, attempt_id: uuid.UUID, *, now: datetime | None = None
) -> Attempt:
    now = now or datetime.now(UTC)
    attempt = _owned(session, user, attempt_id, lock=True)
    if attempt.status is AttemptStatus.SUBMITTED:
        return attempt  # idempotent: a retried submit returns the same result
    if not _expire_if_due(attempt, now):
        _finalize(attempt, at=now, auto=False)
    session.flush()
    return attempt


def list_attempts(
    session: Session, user: User, *, offset: int, limit: int, now: datetime | None = None
) -> tuple[list[Attempt], int]:
    now = now or datetime.now(UTC)
    base = select(Attempt).where(Attempt.user_id == user.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = list(
        session.scalars(
            base.order_by(Attempt.started_at.desc(), Attempt.id)
            .offset(offset)
            .limit(limit)
            .with_for_update()
        )
    )
    if any([_expire_if_due(a, now) for a in rows]):  # noqa: C419 - expire every overdue row
        session.flush()
    return rows, total


def is_revealed(attempt: Attempt, item: AttemptItem) -> bool:
    """Whether the learner may now see this item's answer key and explanation."""
    return attempt.status is AttemptStatus.SUBMITTED or item.locked_at is not None
