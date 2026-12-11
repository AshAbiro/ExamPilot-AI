"""Admin API: writing tasks (authoring and four-eyes review) and reviewer feedback."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.admin.deps import Reviewer, Viewer
from app.api.deps import PageParamsDep, SessionDep
from app.models.enums import ContentStatus
from app.models.writing import WritingSubmission
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.content import ContentReview
from app.schemas.writing import (
    AdminWritingTaskOut,
    FeedbackIn,
    FeedbackOut,
    ReviewQueueItem,
    WritingTaskIn,
    WritingTaskOut,
)
from app.services import audit_service, writing_service

router = APIRouter(prefix="/writing", responses=ERROR_RESPONSES)


def _queue_item(submission: WritingSubmission) -> ReviewQueueItem:
    feedback = submission.feedback
    return ReviewQueueItem(
        id=submission.id,
        task=WritingTaskOut.model_validate(submission.task),
        body=submission.body,
        word_count=submission.word_count,
        submitted_at=submission.submitted_at,
        feedback=FeedbackOut.model_validate(feedback) if feedback is not None else None,
    )


@router.get("/tasks", response_model=Page[AdminWritingTaskOut])
def list_tasks(
    _: Viewer,
    session: SessionDep,
    page_params: PageParamsDep,
    status_filter: Annotated[ContentStatus | None, Query(alias="status")] = None,
) -> Page[AdminWritingTaskOut]:
    rows, total = writing_service.list_tasks(
        session, offset=page_params.offset, limit=page_params.page_size, status=status_filter
    )
    items = [AdminWritingTaskOut.model_validate(t) for t in rows]
    return Page[AdminWritingTaskOut].build(items, total, page_params)


@router.post("/tasks", response_model=AdminWritingTaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    principal: Reviewer, session: SessionDep, body: WritingTaskIn
) -> AdminWritingTaskOut:
    task = writing_service.create_task(
        session, writing_service.TaskInput(**body.model_dump()), author=principal.actor
    )
    session.commit()
    return AdminWritingTaskOut.model_validate(task)


@router.post(
    "/tasks/{task_id}/review", response_model=AdminWritingTaskOut, responses=NOT_FOUND_RESPONSE
)
def review_task(
    principal: Reviewer, session: SessionDep, task_id: uuid.UUID, body: ContentReview
) -> AdminWritingTaskOut:
    task = writing_service.review_task(
        session, task_id, reviewer=principal.actor, approve=body.approve, notes=body.notes
    )
    audit_service.record(
        session,
        actor=principal.actor,
        action="writing_task.approve" if body.approve else "writing_task.reject",
        target_type="writing_task",
        target_id=task.id,
        detail={"notes": body.notes},
    )
    session.commit()
    return AdminWritingTaskOut.model_validate(task)


@router.post(
    "/tasks/{task_id}/retire", response_model=AdminWritingTaskOut, responses=NOT_FOUND_RESPONSE
)
def retire_task(
    principal: Reviewer, session: SessionDep, task_id: uuid.UUID
) -> AdminWritingTaskOut:
    task = writing_service.retire_task(session, task_id)
    audit_service.record(
        session,
        actor=principal.actor,
        action="writing_task.retire",
        target_type="writing_task",
        target_id=task.id,
    )
    session.commit()
    return AdminWritingTaskOut.model_validate(task)


@router.get("/submissions", response_model=Page[ReviewQueueItem])
def review_queue(
    _: Reviewer,
    session: SessionDep,
    page_params: PageParamsDep,
    awaiting_feedback: bool = True,
) -> Page[ReviewQueueItem]:
    """Submitted responses, oldest first. Learner identities are never included."""
    rows, total = writing_service.review_queue(
        session,
        offset=page_params.offset,
        limit=page_params.page_size,
        awaiting_only=awaiting_feedback,
    )
    return Page[ReviewQueueItem].build([_queue_item(s) for s in rows], total, page_params)


@router.post(
    "/submissions/{submission_id}/feedback",
    response_model=ReviewQueueItem,
    status_code=status.HTTP_201_CREATED,
    responses=NOT_FOUND_RESPONSE,
)
def give_feedback(
    principal: Reviewer, session: SessionDep, submission_id: uuid.UUID, body: FeedbackIn
) -> ReviewQueueItem:
    writing_service.give_feedback(
        session,
        submission_id,
        reviewer=principal.actor,
        overall=body.overall,
        comments=body.comments,
        estimated_band=body.estimated_band,
    )
    session.commit()
    return _queue_item(writing_service.get_submitted(session, submission_id))
