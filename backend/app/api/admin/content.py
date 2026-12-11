"""/api/v1/admin/questions and /passages: question-bank authoring and review.

Reviewers author and review content; nobody reviews their own work. Approval
also needs an explanation, eligible source rights for resource-derived
content, and an approved passage. Learners only ever see approved content.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.admin.deps import Reviewer, Viewer
from app.api.deps import PageParamsDep, SessionDep
from app.models.enums import ContentStatus, PracticeContentOrigin
from app.models.exam import SLUG_PATTERN
from app.schemas.common import NOT_FOUND_RESPONSE, Page
from app.schemas.content import ContentReview, PassageIn, PassageOut, QuestionIn, QuestionOut
from app.services import audit_service
from app.services import question_service as qs

router = APIRouter()

StatusQuery = Annotated[ContentStatus | None, Query(alias="status")]
# Full-text search (web-search syntax: "quoted phrase", or, -word).
SearchQuery = Annotated[
    str | None, Query(min_length=1, max_length=qs.MAX_SEARCH_CHARS, description="Search text")
]


def _input(body: QuestionIn) -> qs.QuestionInput:
    fields = body.model_dump(exclude={"options"})
    options = [qs.OptionInput(key=o.key, text=o.text) for o in body.options]
    return qs.QuestionInput(**fields, options=options)


def _out(question: object) -> QuestionOut:
    return QuestionOut.model_validate(question)


# ---------------------------------------------------------------- questions
@router.get("/questions", response_model=Page[QuestionOut])
def list_questions(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: StatusQuery = None,
    origin: PracticeContentOrigin | None = None,
    exam: Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=80)] = None,
    passage_id: uuid.UUID | None = None,
    q: SearchQuery = None,
) -> Page[QuestionOut]:
    rows, total = qs.list_questions(
        session,
        page_params,
        status=status_filter,
        origin=origin,
        exam_slug=exam,
        passage_id=passage_id,
        text=q,
    )
    return Page[QuestionOut].build([_out(q) for q in rows], total, page_params)


@router.get("/questions/{question_id}", response_model=QuestionOut, responses=NOT_FOUND_RESPONSE)
def get_question(_: Viewer, session: SessionDep, question_id: uuid.UUID) -> QuestionOut:
    return _out(qs.get_question(session, question_id))


@router.post("/questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(principal: Reviewer, session: SessionDep, body: QuestionIn) -> QuestionOut:
    question = qs.create_question(session, _input(body), author=principal.actor)
    session.commit()
    return _out(question)


@router.put("/questions/{question_id}", response_model=QuestionOut)
def update_question(
    principal: Reviewer, session: SessionDep, question_id: uuid.UUID, body: QuestionIn
) -> QuestionOut:
    question = qs.update_question(session, question_id, _input(body), editor=principal.actor)
    session.commit()
    return _out(question)


@router.post("/questions/{question_id}/submit", response_model=QuestionOut)
def submit_question(_: Reviewer, session: SessionDep, question_id: uuid.UUID) -> QuestionOut:
    question = qs.submit_for_review(session, question_id)
    session.commit()
    return _out(question)


@router.post("/questions/{question_id}/review", response_model=QuestionOut)
def review_question(
    principal: Reviewer, session: SessionDep, question_id: uuid.UUID, body: ContentReview
) -> QuestionOut:
    question = qs.review_question(
        session, question_id, reviewer=principal.actor, approve=body.approve, notes=body.notes
    )
    audit_service.record(
        session,
        actor=principal.actor,
        action="question.approve" if body.approve else "question.reject",
        target_type="question",
        target_id=question.id,
        detail={"notes": body.notes},
    )
    session.commit()
    return _out(question)


@router.post(
    "/questions/{question_id}/revise",
    response_model=QuestionOut,
    status_code=status.HTTP_201_CREATED,
)
def revise_question(
    principal: Reviewer, session: SessionDep, question_id: uuid.UUID
) -> QuestionOut:
    question = qs.revise_question(session, question_id, author=principal.actor)
    session.commit()
    return _out(question)


@router.post("/questions/{question_id}/retire", response_model=QuestionOut)
def retire_question(
    principal: Reviewer, session: SessionDep, question_id: uuid.UUID
) -> QuestionOut:
    question = qs.retire_question(session, question_id)
    audit_service.record(
        session,
        actor=principal.actor,
        action="question.retire",
        target_type="question",
        target_id=question.id,
    )
    session.commit()
    return _out(question)


# ----------------------------------------------------------------- passages
@router.get("/passages", response_model=Page[PassageOut])
def list_passages(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: StatusQuery = None,
    q: SearchQuery = None,
) -> Page[PassageOut]:
    rows, total = qs.list_passages(session, page_params, status=status_filter, text=q)
    items = [PassageOut.model_validate(p) for p in rows]
    return Page[PassageOut].build(items, total, page_params)


@router.get("/passages/{passage_id}", response_model=PassageOut, responses=NOT_FOUND_RESPONSE)
def get_passage(_: Viewer, session: SessionDep, passage_id: uuid.UUID) -> PassageOut:
    return PassageOut.model_validate(qs.get_passage(session, passage_id))


@router.post("/passages", response_model=PassageOut, status_code=status.HTTP_201_CREATED)
def create_passage(principal: Reviewer, session: SessionDep, body: PassageIn) -> PassageOut:
    passage = qs.create_passage(session, **body.model_dump(), author=principal.actor)
    session.commit()
    return PassageOut.model_validate(passage)


@router.post("/passages/{passage_id}/review", response_model=PassageOut)
def review_passage(
    principal: Reviewer, session: SessionDep, passage_id: uuid.UUID, body: ContentReview
) -> PassageOut:
    passage = qs.review_passage(
        session, passage_id, reviewer=principal.actor, approve=body.approve, notes=body.notes
    )
    audit_service.record(
        session,
        actor=principal.actor,
        action="passage.approve" if body.approve else "passage.reject",
        target_type="passage",
        target_id=passage.id,
        detail={"notes": body.notes},
    )
    session.commit()
    return PassageOut.model_validate(passage)
