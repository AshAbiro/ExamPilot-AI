"""/api/v1/writing: approved writing tasks and the signed-in learner's responses."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import PageParamsDep, SessionDep
from app.api.v1.account import Me
from app.models.enums import ContentStatus
from app.models.writing import WritingSubmission
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.writing import (
    FeedbackOut,
    WritingSave,
    WritingStart,
    WritingSubmissionOut,
    WritingTaskOut,
)
from app.services import writing_service

router = APIRouter(prefix="/writing", tags=["writing"], responses=ERROR_RESPONSES)


def submission_out(submission: WritingSubmission) -> WritingSubmissionOut:
    feedback = submission.feedback
    return WritingSubmissionOut(
        id=submission.id,
        task=WritingTaskOut.model_validate(submission.task),
        status=submission.status,
        body=submission.body,
        word_count=submission.word_count,
        started_at=submission.started_at,
        submitted_at=submission.submitted_at,
        updated_at=submission.updated_at,
        feedback=FeedbackOut.model_validate(feedback) if feedback is not None else None,
    )


@router.get("/tasks", response_model=Page[WritingTaskOut])
def list_tasks(
    _: Me,
    session: SessionDep,
    page_params: PageParamsDep,
    exam_slug: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[WritingTaskOut]:
    rows, total = writing_service.list_tasks(
        session,
        offset=page_params.offset,
        limit=page_params.page_size,
        status=ContentStatus.APPROVED,
        exam_slug=exam_slug,
    )
    items = [WritingTaskOut.model_validate(t) for t in rows]
    return Page[WritingTaskOut].build(items, total, page_params)


@router.post(
    "/submissions", response_model=WritingSubmissionOut, status_code=status.HTTP_201_CREATED
)
def start(body: WritingStart, me: Me, session: SessionDep) -> WritingSubmissionOut:
    submission = writing_service.start(session, me.user, body.task_id)
    session.commit()
    session.refresh(submission)
    return submission_out(submission)


@router.get("/submissions", response_model=Page[WritingSubmissionOut])
def list_submissions(
    me: Me, session: SessionDep, page_params: PageParamsDep
) -> Page[WritingSubmissionOut]:
    rows, total = writing_service.list_mine(
        session, me.user, offset=page_params.offset, limit=page_params.page_size
    )
    return Page[WritingSubmissionOut].build([submission_out(s) for s in rows], total, page_params)


@router.get(
    "/submissions/{submission_id}",
    response_model=WritingSubmissionOut,
    responses=NOT_FOUND_RESPONSE,
)
def get_submission(submission_id: uuid.UUID, me: Me, session: SessionDep) -> WritingSubmissionOut:
    return submission_out(writing_service.get_mine(session, me.user, submission_id))


@router.put(
    "/submissions/{submission_id}",
    response_model=WritingSubmissionOut,
    responses=NOT_FOUND_RESPONSE,
)
def save(
    submission_id: uuid.UUID, body: WritingSave, me: Me, session: SessionDep
) -> WritingSubmissionOut:
    submission = writing_service.save(session, me.user, submission_id, body.body)
    session.commit()
    session.refresh(submission)
    return submission_out(submission)


@router.post(
    "/submissions/{submission_id}/submit",
    response_model=WritingSubmissionOut,
    responses=NOT_FOUND_RESPONSE,
)
def submit(submission_id: uuid.UUID, me: Me, session: SessionDep) -> WritingSubmissionOut:
    submission = writing_service.submit(session, me.user, submission_id)
    session.commit()
    session.refresh(submission)
    return submission_out(submission)


@router.delete(
    "/submissions/{submission_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND_RESPONSE,
)
def delete_draft(submission_id: uuid.UUID, me: Me, session: SessionDep) -> Response:
    writing_service.delete_draft(session, me.user, submission_id)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
