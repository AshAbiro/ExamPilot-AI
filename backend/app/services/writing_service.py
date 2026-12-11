"""Writing practice: reviewed tasks, learner drafts and submissions, reviewer feedback.

* Learners see only approved tasks. A task is approved by a reviewer who is
  not its author; resource-derived tasks also need a resource whose rights
  allow use in the question bank.
* A response is a draft until the learner submits it; submitted text never
  changes. The server counts the words.
* Feedback is written once, by a human reviewer, on a submitted response.
  Reviewers see the response, never the learner's name or email.
* No automatic or AI scoring happens here (no AI provider is authorised).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError, PolicyViolationError
from app.models.account import User
from app.models.enums import (
    ContentStatus,
    PracticeContentOrigin,
    QuestionType,
    StudyLanguage,
    WritingSubmissionStatus,
)
from app.models.exam import Exam
from app.models.resource import ResourceRecord
from app.models.writing import MAX_TEXT_CHARS, WritingFeedback, WritingSubmission, WritingTask
from app.services import audit_service
from app.services.question_service import QuestionInput, check_provenance
from app.services.resource_policy import is_public_question_bank_eligible

MAX_OPEN_DRAFTS: Final = 20
FEEDBACK_CRITERIA: Final = ("content", "organisation", "vocabulary", "grammar")
MAX_COMMENT_CHARS: Final = 4000
_WORD = re.compile(r"\S+")


def count_words(body: str) -> int:
    """Words are runs of non-space characters (works for English and Bangla)."""
    return len(_WORD.findall(body))


@dataclass(frozen=True, slots=True)
class TaskInput:
    title: str
    prompt: str
    origin: PracticeContentOrigin
    exam_slug: str | None = None
    min_words: int | None = None
    suggested_minutes: int | None = None
    language: StudyLanguage = StudyLanguage.EN
    source_resource_id: uuid.UUID | None = None
    source_reference: str | None = None
    ai_model: str | None = None
    ai_prompt_version: str | None = None


# -------------------------------------------------------------------- tasks


def create_task(session: Session, data: TaskInput, *, author: str) -> WritingTask:
    check_provenance(
        session,
        QuestionInput(
            question_type=QuestionType.SHORT_ANSWER,
            prompt="-",
            answer_spec={},
            origin=data.origin,
            options=[],
            source_resource_id=data.source_resource_id,
            ai_model=data.ai_model,
            ai_prompt_version=data.ai_prompt_version,
        ),
    )
    if not data.title.strip() or not data.prompt.strip():
        raise InvalidInputError("A writing task needs a title and a prompt.")
    exam_id = None
    if data.exam_slug is not None:
        exam_id = session.scalar(select(Exam.id).where(Exam.slug == data.exam_slug))
        if exam_id is None:
            raise InvalidInputError(f"Unknown exam '{data.exam_slug}'.")
    task = WritingTask(
        exam_id=exam_id,
        title=data.title.strip(),
        prompt=data.prompt.strip(),
        min_words=data.min_words,
        suggested_minutes=data.suggested_minutes,
        language=data.language,
        origin=data.origin,
        source_resource_id=data.source_resource_id,
        source_reference=data.source_reference,
        ai_model=data.ai_model,
        ai_prompt_version=data.ai_prompt_version,
        created_by=author[:120],
        status=ContentStatus.PENDING_REVIEW,
    )
    session.add(task)
    session.flush()
    return task


def get_task(session: Session, task_id: uuid.UUID, *, approved_only: bool = False) -> WritingTask:
    task = session.get(WritingTask, task_id)
    if task is None or (approved_only and task.status is not ContentStatus.APPROVED):
        raise NotFoundError("Writing task not found.")
    return task


def review_task(
    session: Session,
    task_id: uuid.UUID,
    *,
    reviewer: str,
    approve: bool,
    notes: str | None,
    now: datetime | None = None,
) -> WritingTask:
    task = session.scalar(select(WritingTask).where(WritingTask.id == task_id).with_for_update())
    if task is None:
        raise NotFoundError("Writing task not found.")
    if task.status is not ContentStatus.PENDING_REVIEW:
        raise ConflictError(f"Only pending tasks can be reviewed ({task.status.value}).")
    if reviewer[:120] == task.created_by:
        raise PolicyViolationError("The author cannot review their own task.")
    if approve and task.origin is PracticeContentOrigin.LICENSED_RESOURCE:
        resource = (
            session.get(ResourceRecord, task.source_resource_id)
            if task.source_resource_id
            else None
        )
        if resource is None or not is_public_question_bank_eligible(resource):
            raise PolicyViolationError(
                "Cannot approve: the source resource is not eligible for the question bank."
            )
    if not approve and not (notes or "").strip():
        raise InvalidInputError("Explain why the task is rejected.")
    task.status = ContentStatus.APPROVED if approve else ContentStatus.REJECTED
    task.reviewed_by = reviewer[:120]
    task.reviewed_at = now or datetime.now(UTC)
    task.review_notes = (notes or "").strip() or None
    session.flush()
    return task


def retire_task(session: Session, task_id: uuid.UUID) -> WritingTask:
    task = get_task(session, task_id)
    if task.status is not ContentStatus.APPROVED:
        raise ConflictError("Only approved tasks can be retired.")
    task.status = ContentStatus.RETIRED
    session.flush()
    return task


def list_tasks(
    session: Session,
    *,
    offset: int,
    limit: int,
    status: ContentStatus | None = None,
    exam_slug: str | None = None,
) -> tuple[list[WritingTask], int]:
    query = select(WritingTask)
    if status is not None:
        query = query.where(WritingTask.status == status)
    if exam_slug is not None:
        query = query.join(Exam, Exam.id == WritingTask.exam_id).where(Exam.slug == exam_slug)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(WritingTask.created_at.desc(), WritingTask.id).offset(offset).limit(limit)
    )
    return list(rows), total


# --------------------------------------------------------------- responses


def _owned(session: Session, user: User, submission_id: uuid.UUID) -> WritingSubmission:
    submission = session.scalar(
        select(WritingSubmission)
        .where(WritingSubmission.id == submission_id, WritingSubmission.user_id == user.id)
        .with_for_update(of=WritingSubmission)
    )
    if submission is None:
        raise NotFoundError("Writing response not found.")
    return submission


def start(
    session: Session, user: User, task_id: uuid.UUID, *, now: datetime | None = None
) -> WritingSubmission:
    task = get_task(session, task_id, approved_only=True)
    drafts = session.scalar(
        select(func.count()).where(
            WritingSubmission.user_id == user.id,
            WritingSubmission.status == WritingSubmissionStatus.DRAFT,
        )
    )
    if (drafts or 0) >= MAX_OPEN_DRAFTS:
        raise ConflictError("Too many drafts; submit or delete some before starting more.")
    submission = WritingSubmission(
        user_id=user.id,
        task_id=task.id,
        task=task,
        status=WritingSubmissionStatus.DRAFT,
        body="",
        word_count=0,
        started_at=now or datetime.now(UTC),
    )
    session.add(submission)
    session.flush()
    return submission


def save(session: Session, user: User, submission_id: uuid.UUID, body: str) -> WritingSubmission:
    submission = _owned(session, user, submission_id)
    if submission.status is not WritingSubmissionStatus.DRAFT:
        raise ConflictError("This response is already submitted.", code="writing_submitted")
    if len(body) > MAX_TEXT_CHARS:
        raise InvalidInputError(f"The response is longer than {MAX_TEXT_CHARS} characters.")
    submission.body = body
    submission.word_count = count_words(body)
    session.flush()
    return submission


def submit(
    session: Session, user: User, submission_id: uuid.UUID, *, now: datetime | None = None
) -> WritingSubmission:
    submission = _owned(session, user, submission_id)
    if submission.status is WritingSubmissionStatus.SUBMITTED:
        return submission  # idempotent
    if submission.word_count == 0:
        raise InvalidInputError("Write something before submitting.")
    submission.status = WritingSubmissionStatus.SUBMITTED
    submission.submitted_at = now or datetime.now(UTC)
    session.flush()
    return submission


def delete_draft(session: Session, user: User, submission_id: uuid.UUID) -> None:
    submission = _owned(session, user, submission_id)
    if submission.status is not WritingSubmissionStatus.DRAFT:
        raise ConflictError("Submitted responses are kept.", code="writing_submitted")
    session.delete(submission)
    session.flush()


def get_mine(session: Session, user: User, submission_id: uuid.UUID) -> WritingSubmission:
    submission = session.scalar(
        select(WritingSubmission).where(
            WritingSubmission.id == submission_id, WritingSubmission.user_id == user.id
        )
    )
    if submission is None:
        raise NotFoundError("Writing response not found.")
    return submission


def list_mine(
    session: Session, user: User, *, offset: int, limit: int
) -> tuple[list[WritingSubmission], int]:
    query = select(WritingSubmission).where(WritingSubmission.user_id == user.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(WritingSubmission.started_at.desc(), WritingSubmission.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), total


# ----------------------------------------------------------------- feedback


def review_queue(
    session: Session, *, offset: int, limit: int, awaiting_only: bool = True
) -> tuple[list[WritingSubmission], int]:
    """Submitted responses, oldest first; by default only those without feedback."""
    query = select(WritingSubmission).where(
        WritingSubmission.status == WritingSubmissionStatus.SUBMITTED
    )
    if awaiting_only:
        query = query.where(
            ~select(WritingFeedback.id)
            .where(WritingFeedback.submission_id == WritingSubmission.id)
            .exists()
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(WritingSubmission.submitted_at, WritingSubmission.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows), total


def get_submitted(session: Session, submission_id: uuid.UUID) -> WritingSubmission:
    submission = session.get(WritingSubmission, submission_id)
    if submission is None or submission.status is not WritingSubmissionStatus.SUBMITTED:
        raise NotFoundError("Submitted response not found.")
    return submission


def give_feedback(
    session: Session,
    submission_id: uuid.UUID,
    *,
    reviewer: str,
    overall: str,
    comments: dict[str, str],
    estimated_band: Decimal | None = None,
    now: datetime | None = None,
) -> WritingFeedback:
    submission = session.scalar(
        select(WritingSubmission)
        .where(WritingSubmission.id == submission_id)
        .with_for_update(of=WritingSubmission)
    )
    if submission is None or submission.status is not WritingSubmissionStatus.SUBMITTED:
        raise NotFoundError("Submitted response not found.")
    if submission.feedback is not None:
        raise ConflictError("This response already has feedback.")
    unknown = set(comments) - set(FEEDBACK_CRITERIA)
    if unknown:
        raise InvalidInputError(f"Unknown feedback criteria: {', '.join(sorted(unknown))}.")
    cleaned = {k: v.strip() for k, v in comments.items() if v.strip()}
    if any(len(v) > MAX_COMMENT_CHARS for v in [*cleaned.values(), overall]):
        raise InvalidInputError(f"Each comment is limited to {MAX_COMMENT_CHARS} characters.")
    if not overall.strip():
        raise InvalidInputError("Give an overall comment.")
    if estimated_band is not None and (
        not 1 <= estimated_band <= 9 or (estimated_band * 2) % 1 != 0
    ):
        raise InvalidInputError("An estimated band is from 1 to 9 in half steps.")
    feedback = WritingFeedback(
        submission_id=submission.id,
        reviewer=reviewer[:120],
        created_at=now or datetime.now(UTC),
        comments=cleaned,
        overall=overall.strip(),
        estimated_band=estimated_band,
    )
    session.add(feedback)
    session.flush()
    session.refresh(submission, ["feedback"])
    audit_service.record(
        session,
        actor=reviewer,
        action="writing.feedback",
        target_type="writing_submission",
        target_id=submission.id,
        detail={"estimated_band": str(estimated_band) if estimated_band is not None else None},
    )
    return feedback
