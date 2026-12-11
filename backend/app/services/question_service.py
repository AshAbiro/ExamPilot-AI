"""Question bank authoring and review (Phase 1.5).

Workflow: draft -> pending_review -> approved | rejected; approved -> retired.
Only drafts and rejected items can be edited. An approved question is changed
by ``revise``, which creates a new draft version that supersedes it; the old
version stays approved (and in use) until the new one is approved, at which
point the old one is retired.

Approval rules (also enforced by database constraints where possible):
* the reviewer is not the author;
* the question has an explanation and a valid answer key;
* content derived from a resource may be approved only while that resource
  is eligible for the public question bank (approved, verified, redistribution
  and commercial use allowed) — unknown rights never qualify;
* AI-generated content records its model and prompt version and still needs a
  human reviewer; it is labelled as AI-generated wherever it is shown;
* a question attached to a passage needs that passage approved first.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import ColumnElement, func, literal_column, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, InvalidInputError, NotFoundError, PolicyViolationError
from app.models.content import Passage, Question, QuestionOption
from app.models.enums import ContentStatus, PracticeContentOrigin, QuestionType, StudyLanguage
from app.models.exam import Exam, Subject, Topic
from app.models.resource import ResourceRecord
from app.schemas.common import PageParams
from app.services.answer_rules import validate_answer_spec
from app.services.resource_policy import is_public_question_bank_eligible

_EDITABLE = frozenset({ContentStatus.DRAFT, ContentStatus.REJECTED})


@dataclass(frozen=True, slots=True)
class OptionInput:
    key: str
    text: str


@dataclass(slots=True)
class QuestionInput:
    question_type: QuestionType
    prompt: str
    answer_spec: dict[str, Any]
    origin: PracticeContentOrigin
    options: list[OptionInput]
    explanation: str | None = None
    difficulty: int = 3
    points: int = 1
    language: StudyLanguage = StudyLanguage.EN
    exam_slug: str | None = None
    subject_slug: str | None = None
    topic_slug: str | None = None
    section_slug: str | None = None
    passage_id: uuid.UUID | None = None
    source_resource_id: uuid.UUID | None = None
    source_reference: str | None = None
    ai_model: str | None = None
    ai_prompt_version: str | None = None


def _resolve_taxonomy(session: Session, question: Question, data: QuestionInput) -> None:
    question.exam_id = None
    if data.exam_slug is not None:
        question.exam_id = session.scalar(select(Exam.id).where(Exam.slug == data.exam_slug))
        if question.exam_id is None:
            raise InvalidInputError(f"Unknown exam '{data.exam_slug}'.")
    question.subject_id = None
    if data.subject_slug is not None:
        question.subject_id = session.scalar(
            select(Subject.id).where(Subject.slug == data.subject_slug)
        )
        if question.subject_id is None:
            raise InvalidInputError(f"Unknown subject '{data.subject_slug}'.")
    question.topic_id = None
    if data.topic_slug is not None:
        if question.subject_id is None:
            raise InvalidInputError("A topic needs its subject.")
        question.topic_id = session.scalar(
            select(Topic.id).where(
                Topic.slug == data.topic_slug, Topic.subject_id == question.subject_id
            )
        )
        if question.topic_id is None:
            raise InvalidInputError(f"Unknown topic '{data.topic_slug}' for that subject.")


def check_provenance(session: Session, data: QuestionInput) -> None:
    if data.origin is PracticeContentOrigin.LICENSED_RESOURCE:
        if data.source_resource_id is None:
            raise InvalidInputError("Content from a resource must name that resource.")
        if session.get(ResourceRecord, data.source_resource_id) is None:
            raise InvalidInputError("The source resource does not exist.")
    elif data.source_resource_id is not None:
        raise InvalidInputError("Only resource-derived content may name a source resource.")
    if data.origin is PracticeContentOrigin.AI_GENERATED:
        if not (data.ai_model and data.ai_prompt_version):
            raise InvalidInputError(
                "AI-generated content must record its model and prompt version."
            )
    elif data.ai_model or data.ai_prompt_version:
        raise InvalidInputError("Only AI-generated content may record a model.")
    if data.passage_id is not None and session.get(Passage, data.passage_id) is None:
        raise InvalidInputError("The passage does not exist.")


def _apply(session: Session, question: Question, data: QuestionInput) -> None:
    prompt = data.prompt.strip()
    if not prompt:
        raise InvalidInputError("The question prompt cannot be empty.")
    if not 1 <= data.difficulty <= 5:
        raise InvalidInputError("Difficulty must be from 1 to 5.")
    keys = [o.key for o in data.options]
    if len(set(keys)) != len(keys):
        raise InvalidInputError("Option keys must be unique.")
    check_provenance(session, data)
    _resolve_taxonomy(session, question, data)
    question.answer_spec = validate_answer_spec(data.question_type, data.answer_spec, keys)
    question.question_type = data.question_type
    question.prompt = prompt
    question.explanation = (data.explanation or "").strip() or None
    question.difficulty = data.difficulty
    question.points = data.points
    question.language = data.language
    question.section_slug = data.section_slug
    question.passage_id = data.passage_id
    question.origin = data.origin
    question.source_resource_id = data.source_resource_id
    question.source_reference = data.source_reference
    question.ai_model = data.ai_model
    question.ai_prompt_version = data.ai_prompt_version
    question.options.clear()
    session.flush()  # delete old options before reusing their keys
    for position, option in enumerate(data.options, start=1):
        text = option.text.strip()
        if not text:
            raise InvalidInputError("Option text cannot be empty.")
        question.options.append(QuestionOption(key=option.key, text=text, position=position))


def create_question(session: Session, data: QuestionInput, *, author: str) -> Question:
    question = Question(created_by=author[:120], status=ContentStatus.DRAFT, version=1)
    _apply(session, question, data)  # validate fully before the row exists
    session.add(question)
    session.flush()
    return question


def get_question(session: Session, question_id: uuid.UUID) -> Question:
    question = session.get(Question, question_id)
    if question is None:
        raise NotFoundError("Question not found.")
    return question


def update_question(
    session: Session, question_id: uuid.UUID, data: QuestionInput, *, editor: str
) -> Question:
    question = get_question(session, question_id)
    if question.status not in _EDITABLE:
        raise ConflictError(
            f"A {question.status.value} question cannot be edited; revise it to make a new version."
        )
    _apply(session, question, data)
    question.status = ContentStatus.DRAFT
    question.created_by = editor[:120]  # the last editor is the author for four-eyes review
    question.reviewed_by = question.reviewed_at = question.review_notes = None
    session.flush()
    return question


def submit_for_review(session: Session, question_id: uuid.UUID) -> Question:
    question = get_question(session, question_id)
    if question.status not in _EDITABLE:
        raise ConflictError(f"Only drafts can be submitted (status is {question.status.value}).")
    question.status = ContentStatus.PENDING_REVIEW
    session.flush()
    return question


def approval_blockers(session: Session, question: Question, reviewer: str) -> list[str]:
    blockers: list[str] = []
    if question.status is not ContentStatus.PENDING_REVIEW:
        blockers.append(f"question is {question.status.value}, not pending review")
    if reviewer == question.created_by:
        blockers.append("the author cannot approve their own question")
    if not question.explanation:
        blockers.append("an explanation is required")
    if question.origin is PracticeContentOrigin.LICENSED_RESOURCE:
        resource = (
            session.get(ResourceRecord, question.source_resource_id)
            if question.source_resource_id
            else None
        )
        if resource is None or not is_public_question_bank_eligible(resource):
            blockers.append(
                "the source resource is not eligible for the question bank "
                "(needs approval, verified rights, redistribution and commercial use allowed)"
            )
    if question.passage_id is not None:
        passage = session.get(Passage, question.passage_id)
        if passage is None or passage.status is not ContentStatus.APPROVED:
            blockers.append("its passage must be approved first")
    return blockers


def review_question(
    session: Session,
    question_id: uuid.UUID,
    *,
    reviewer: str,
    approve: bool,
    notes: str | None,
    now: datetime | None = None,
) -> Question:
    now = now or datetime.now(UTC)
    question = get_question(session, question_id)
    reviewer = reviewer[:120]
    if question.status is not ContentStatus.PENDING_REVIEW:
        raise ConflictError(f"Only pending questions can be reviewed ({question.status.value}).")
    if reviewer == question.created_by:
        raise PolicyViolationError("The author cannot review their own question.")
    if approve:
        blockers = approval_blockers(session, question, reviewer)
        if blockers:
            raise PolicyViolationError("Cannot approve: " + "; ".join(blockers) + ".")
    elif not (notes or "").strip():
        raise InvalidInputError("Explain why the question is rejected.")
    question.status = ContentStatus.APPROVED if approve else ContentStatus.REJECTED
    question.reviewed_by = reviewer
    question.reviewed_at = now
    question.review_notes = (notes or "").strip() or None
    if approve and question.supersedes_id is not None:
        previous = session.get(Question, question.supersedes_id)
        if previous is not None and previous.status is ContentStatus.APPROVED:
            previous.status = ContentStatus.RETIRED
    session.flush()
    return question


def revise_question(session: Session, question_id: uuid.UUID, *, author: str) -> Question:
    """Start a new draft version of an approved question."""
    current = get_question(session, question_id)
    if current.status is not ContentStatus.APPROVED:
        raise ConflictError("Only approved questions are revised; edit drafts directly.")
    if session.scalar(select(Question.id).where(Question.supersedes_id == current.id)):
        raise ConflictError("A newer version of this question already exists.")
    draft = Question(
        created_by=author[:120],
        status=ContentStatus.DRAFT,
        version=current.version + 1,
        supersedes_id=current.id,
        passage_id=current.passage_id,
        exam_id=current.exam_id,
        subject_id=current.subject_id,
        topic_id=current.topic_id,
        section_slug=current.section_slug,
        question_type=current.question_type,
        prompt=current.prompt,
        answer_spec=dict(current.answer_spec),
        explanation=current.explanation,
        difficulty=current.difficulty,
        points=current.points,
        language=current.language,
        origin=current.origin,
        source_resource_id=current.source_resource_id,
        source_reference=current.source_reference,
        ai_model=current.ai_model,
        ai_prompt_version=current.ai_prompt_version,
        options=[
            QuestionOption(key=o.key, text=o.text, position=o.position) for o in current.options
        ],
    )
    session.add(draft)
    session.flush()
    return draft


def retire_question(session: Session, question_id: uuid.UUID) -> Question:
    question = get_question(session, question_id)
    if question.status is not ContentStatus.APPROVED:
        raise ConflictError("Only approved questions can be retired.")
    question.status = ContentStatus.RETIRED
    session.flush()
    return question


# ---------------------------------------------------------------- passages


def create_passage(
    session: Session,
    *,
    title: str,
    body: str,
    origin: PracticeContentOrigin,
    author: str,
    language: StudyLanguage = StudyLanguage.EN,
    source_resource_id: uuid.UUID | None = None,
    source_reference: str | None = None,
    ai_model: str | None = None,
    ai_prompt_version: str | None = None,
) -> Passage:
    probe = QuestionInput(
        question_type=QuestionType.SHORT_ANSWER,
        prompt="-",
        answer_spec={},
        origin=origin,
        options=[],
        source_resource_id=source_resource_id,
        ai_model=ai_model,
        ai_prompt_version=ai_prompt_version,
    )
    check_provenance(session, probe)
    if not title.strip() or not body.strip():
        raise InvalidInputError("A passage needs a title and a body.")
    passage = Passage(
        title=title.strip(),
        body=body.strip(),
        origin=origin,
        language=language,
        source_resource_id=source_resource_id,
        source_reference=source_reference,
        ai_model=ai_model,
        ai_prompt_version=ai_prompt_version,
        created_by=author[:120],
        status=ContentStatus.PENDING_REVIEW,
    )
    session.add(passage)
    session.flush()
    return passage


def review_passage(
    session: Session,
    passage_id: uuid.UUID,
    *,
    reviewer: str,
    approve: bool,
    notes: str | None,
    now: datetime | None = None,
) -> Passage:
    passage = get_passage(session, passage_id)
    if passage.status is not ContentStatus.PENDING_REVIEW:
        raise ConflictError(f"Only pending passages can be reviewed ({passage.status.value}).")
    if reviewer[:120] == passage.created_by:
        raise PolicyViolationError("The author cannot review their own passage.")
    if approve and passage.origin is PracticeContentOrigin.LICENSED_RESOURCE:
        resource = (
            session.get(ResourceRecord, passage.source_resource_id)
            if passage.source_resource_id
            else None
        )
        if resource is None or not is_public_question_bank_eligible(resource):
            raise PolicyViolationError(
                "Cannot approve: the source resource is not eligible for the question bank."
            )
    if not approve and not (notes or "").strip():
        raise InvalidInputError("Explain why the passage is rejected.")
    passage.status = ContentStatus.APPROVED if approve else ContentStatus.REJECTED
    passage.reviewed_by = reviewer[:120]
    passage.reviewed_at = now or datetime.now(UTC)
    passage.review_notes = (notes or "").strip() or None
    session.flush()
    return passage


# ----------------------------------------------------------------- listings

MAX_SEARCH_CHARS: Final = 200
# Language-neutral: splits on spaces and punctuation, no stemming, so English
# and Bangla text are matched the same way. No index: a scan is fast at the
# bank's size; add a GIN expression index if the bank grows large.
_SEARCH_CONFIG: ColumnElement[Any] = literal_column("'simple'::regconfig")


def _search(document: ColumnElement[str], text: str) -> tuple[ColumnElement[bool], Any]:
    """Full-text match and rank for a staff search (web-search syntax:
    quoted phrases, ``or``, ``-word``)."""
    vector = func.to_tsvector(_SEARCH_CONFIG, document)
    query = func.websearch_to_tsquery(_SEARCH_CONFIG, text)
    return vector.op("@@")(query), func.ts_rank(vector, query)


def list_questions(
    session: Session,
    params: PageParams,
    *,
    status: ContentStatus | None = None,
    origin: PracticeContentOrigin | None = None,
    exam_slug: str | None = None,
    passage_id: uuid.UUID | None = None,
    text: str | None = None,
) -> tuple[list[Question], int]:
    query = select(Question)
    order: list[Any] = [Question.created_at.desc(), Question.id]
    if text:
        document = Question.prompt + " " + func.coalesce(Question.explanation, "")
        match, rank = _search(document, text)
        query = query.where(match)
        order = [rank.desc(), *order]
    if status is not None:
        query = query.where(Question.status == status)
    if origin is not None:
        query = query.where(Question.origin == origin)
    if exam_slug is not None:
        query = query.join(Exam, Exam.id == Question.exam_id).where(Exam.slug == exam_slug)
    if passage_id is not None:
        query = query.where(Question.passage_id == passage_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.options(selectinload(Question.options))
        .order_by(*order)
        .offset(params.offset)
        .limit(params.page_size)
    ).all()
    return list(rows), total


def get_passage(session: Session, passage_id: uuid.UUID) -> Passage:
    passage = session.get(Passage, passage_id)
    if passage is None:
        raise NotFoundError("Passage not found.")
    return passage


def list_passages(
    session: Session,
    params: PageParams,
    *,
    status: ContentStatus | None = None,
    text: str | None = None,
) -> tuple[list[Passage], int]:
    query = select(Passage)
    order: list[Any] = [Passage.created_at.desc(), Passage.id]
    if status is not None:
        query = query.where(Passage.status == status)
    if text:
        match, rank = _search(Passage.title + " " + Passage.body, text)
        query = query.where(match)
        order = [rank.desc(), *order]
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(*order).offset(params.offset).limit(params.page_size)
    ).all()
    return list(rows), total
