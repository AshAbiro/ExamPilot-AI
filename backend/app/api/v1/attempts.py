"""/api/v1/attempts: the signed-in learner's practice, timed, mock and diagnostic attempts."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, status

from app.api.deps import PageParamsDep, SessionDep
from app.api.v1.account import Me
from app.core.errors import ConflictError
from app.models.attempt import Attempt, AttemptItem
from app.models.content import Question
from app.models.enums import QuestionType
from app.schemas.attempt import (
    AnswerRequest,
    AttemptCreate,
    AttemptSummary,
    AttemptView,
    Feedback,
    ItemView,
    OptionView,
    PassageView,
)
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.services import exam_engine

router = APIRouter(prefix="/attempts", tags=["attempts"], responses=ERROR_RESPONSES)

Position = Annotated[int, Path(ge=1, le=200)]


def _summary_fields(attempt: Attempt) -> dict[str, object]:
    return {
        "id": attempt.id,
        "mode": attempt.mode,
        "status": attempt.status,
        "question_count": attempt.question_count,
        "max_points": attempt.max_points,
        "started_at": attempt.started_at,
        "deadline_at": attempt.deadline_at,
        "submitted_at": attempt.submitted_at,
        "auto_submitted": attempt.auto_submitted,
        "answered_count": sum(1 for i in attempt.items if i.response is not None),
        "score_points": attempt.score_points,
        "correct_count": attempt.correct_count,
    }


def _match_items(question: Question) -> list[str]:
    """Item labels of a matching question, in natural order ("2" before "10")."""
    if question.question_type is not QuestionType.MATCHING:
        return []
    labels: list[str] = list(question.answer_spec["pairs"])
    return sorted(labels, key=lambda label: (len(label), label))


def _item(attempt: Attempt, item: AttemptItem) -> ItemView:
    question = item.question
    feedback = None
    if exam_engine.is_revealed(attempt, item) and item.score_fraction is not None:
        feedback = Feedback(
            score_fraction=item.score_fraction,
            points_awarded=(item.score_fraction * item.points).quantize(exam_engine.CENT),
            correct=item.score_fraction == 1,
            answer_key=question.answer_spec,
            explanation=question.explanation,
        )
    return ItemView(
        position=item.position,
        question_id=question.id,
        question_type=question.question_type,
        prompt=question.prompt,
        options=[OptionView(key=o.key, text=o.text) for o in question.options],
        match_items=_match_items(question),
        points=item.points,
        language=question.language,
        origin=question.origin,
        passage_id=question.passage_id,
        response=item.response,
        answered_at=item.answered_at,
        locked=item.locked_at is not None,
        feedback=feedback,
    )


def _view(attempt: Attempt) -> AttemptView:
    passages: dict[uuid.UUID, PassageView] = {}
    for item in attempt.items:
        passage = item.question.passage
        if passage is not None and passage.id not in passages:
            passages[passage.id] = PassageView(
                id=passage.id, title=passage.title, body=passage.body, origin=passage.origin
            )
    return AttemptView.model_validate(
        {
            **_summary_fields(attempt),
            "passages": list(passages.values()),
            "items": [_item(attempt, i) for i in attempt.items],
        }
    )


@router.post("", response_model=AttemptView, status_code=status.HTTP_201_CREATED)
def start_attempt(body: AttemptCreate, me: Me, session: SessionDep) -> AttemptView:
    request = exam_engine.AttemptRequest(**body.model_dump())
    attempt = exam_engine.start_attempt(session, me.user, request)
    session.commit()
    return _view(attempt)


@router.get("", response_model=Page[AttemptSummary])
def list_attempts(me: Me, session: SessionDep, page_params: PageParamsDep) -> Page[AttemptSummary]:
    rows, total = exam_engine.list_attempts(
        session, me.user, offset=page_params.offset, limit=page_params.page_size
    )
    session.commit()  # persists any overdue attempts that were just auto-submitted
    items = [AttemptSummary.model_validate(_summary_fields(a)) for a in rows]
    return Page[AttemptSummary].build(items, total, page_params)


@router.get("/{attempt_id}", response_model=AttemptView, responses=NOT_FOUND_RESPONSE)
def get_attempt(attempt_id: uuid.UUID, me: Me, session: SessionDep) -> AttemptView:
    attempt = exam_engine.get_attempt(session, me.user, attempt_id)
    session.commit()
    return _view(attempt)


@router.put("/{attempt_id}/items/{position}", response_model=ItemView, responses=NOT_FOUND_RESPONSE)
def answer_item(
    attempt_id: uuid.UUID, position: Position, body: AnswerRequest, me: Me, session: SessionDep
) -> ItemView:
    try:
        attempt, item = exam_engine.answer(session, me.user, attempt_id, position, body.response)
    except ConflictError as exc:
        if exc.code == "attempt_expired":
            session.commit()  # the automatic submission found while answering is kept
        raise
    session.commit()
    return _item(attempt, item)


@router.post("/{attempt_id}/submit", response_model=AttemptView, responses=NOT_FOUND_RESPONSE)
def submit_attempt(attempt_id: uuid.UUID, me: Me, session: SessionDep) -> AttemptView:
    attempt = exam_engine.submit(session, me.user, attempt_id)
    session.commit()
    return _view(attempt)
