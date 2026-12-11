"""AI-drafted practice questions (Phase 1.6), behind the AI gateway.

Nothing generated reaches learners directly:

* Each draft is validated like any authored question (answer-key shape,
  options, taxonomy). Invalid drafts are reported and dropped.
* Drafts that repeat an existing question's prompt (ignoring case and
  spacing) are dropped as duplicates.
* Accepted drafts are stored as ``ai_generated`` with the model and prompt
  version, and go straight to *pending review*. The staff member who asked
  for them is recorded as the author, so a **different** reviewer must
  approve each one (the four-eyes rule).
* Grounding: when a passage is given, it must be approved, and the model is
  told to use only that text. Reviewers still check every claim.

With ``EXAMPILOT_AI_PROVIDER=none`` (the default) the endpoint reports that
AI is unavailable; no output is ever invented.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Any, Final

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.errors import AIErrorCode, AIProviderError
from ai_engine.gateway import AIGateway
from ai_engine.providers.base import StructuredOutputRequest
from app.core.errors import AppError, InvalidInputError, ServiceUnavailableError
from app.models.content import Passage, Question
from app.models.enums import ContentStatus, PracticeContentOrigin, QuestionType
from app.services import audit_service
from app.services import question_service as qs

PROMPT_VERSION: Final = "question-drafts-v1"
MAX_BATCH: Final = 10
_SPACES = re.compile(r"\s+")


class DraftOption(BaseModel):
    key: Annotated[str, Field(pattern=r"^[A-Z0-9]{1,3}$")]
    text: Annotated[str, Field(min_length=1, max_length=500)]


class DraftQuestion(BaseModel):
    prompt: Annotated[str, Field(min_length=1, max_length=4000)]
    options: list[DraftOption] = Field(default_factory=list[DraftOption], max_length=12)
    answer_spec: dict[str, Any]
    explanation: Annotated[str, Field(min_length=1, max_length=4000)]
    difficulty: Annotated[int, Field(ge=1, le=5)] = 3


class DraftBatch(BaseModel):
    """The structured output the model must return."""

    questions: list[DraftQuestion] = Field(max_length=MAX_BATCH)


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    question_type: QuestionType
    count: int
    exam_slug: str | None = None
    subject_slug: str | None = None
    topic_hint: str | None = None
    difficulty: int = 3
    passage_id: uuid.UUID | None = None


@dataclass(slots=True)
class GenerationOutcome:
    model: str
    prompt_version: str
    accepted: list[uuid.UUID] = field(default_factory=list[uuid.UUID])
    rejected: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    input_tokens: int | None = None
    output_tokens: int | None = None


_ANSWER_SHAPES: Final[dict[QuestionType, str]] = {
    QuestionType.MULTIPLE_CHOICE: '{"correct": ["B"]} with exactly one option key',
    QuestionType.MULTIPLE_SELECT: '{"correct": ["A", "C"]} with two or more option keys',
    QuestionType.TRUE_FALSE_NOT_GIVEN: '{"answer": "true" | "false" | "not_given"}, no options',
    QuestionType.YES_NO_NOT_GIVEN: '{"answer": "yes" | "no" | "not_given"}, no options',
    QuestionType.SHORT_ANSWER: '{"accepted": ["answer", "variant"], "max_words": 3}, no options',
    QuestionType.SENTENCE_COMPLETION: '{"accepted": ["word"], "max_words": 2}, no options',
    QuestionType.MATCHING: '{"pairs": {"1": "A", "2": "B"}} with options as the choices',
    QuestionType.NUMERIC: '{"value": 42, "tolerance": 0}, no options',
}


def _normalise(text: str) -> str:
    return _SPACES.sub(" ", text).strip().lower()


def build_prompt(data: GenerationRequest, passage: Passage | None) -> tuple[str, str]:
    """(system, prompt) for one batch. Versioned by ``PROMPT_VERSION``."""
    system = (
        "You write original practice questions for learners in Bangladesh. "
        "Never copy questions from published tests or claim to be an official exam. "
        "Every question must have one defensible answer and a short explanation. "
        "Return only JSON matching the schema."
    )
    lines = [
        f"Write {data.count} {data.question_type.value.replace('_', ' ')} questions.",
        f"Difficulty: {data.difficulty} on a 1-5 scale.",
        f"Answer key format: {_ANSWER_SHAPES[data.question_type]}.",
    ]
    if data.topic_hint:
        lines.append(f"Topic: {data.topic_hint}")
    if passage is not None:
        lines.append(
            "Base every question only on this passage; do not use outside facts.\n"
            f"Title: {passage.title}\n---\n{passage.body}\n---"
        )
    return system, "\n".join(lines)


def _check_request(session: Session, data: GenerationRequest) -> Passage | None:
    if not 1 <= data.count <= MAX_BATCH:
        raise InvalidInputError(f"Ask for 1 to {MAX_BATCH} questions at a time.")
    if not 1 <= data.difficulty <= 5:
        raise InvalidInputError("Difficulty must be from 1 to 5.")
    if data.passage_id is None:
        return None
    passage = session.get(Passage, data.passage_id)
    if passage is None or passage.status is not ContentStatus.APPROVED:
        raise InvalidInputError("Ground questions only on an approved passage.")
    return passage


def generate_questions(
    session: Session, gateway: AIGateway, data: GenerationRequest, *, requested_by: str
) -> GenerationOutcome:
    passage = _check_request(session, data)
    system, prompt = build_prompt(data, passage)
    try:
        result = asyncio.run(
            gateway.generate_structured(
                StructuredOutputRequest(prompt=prompt, schema=DraftBatch, system=system)
            )
        )
    except AIProviderError as exc:
        if exc.code is AIErrorCode.PROVIDER_NOT_CONFIGURED:
            raise ServiceUnavailableError(
                "No AI provider is configured.", code="ai_unavailable"
            ) from exc
        raise ServiceUnavailableError(
            f"The AI provider failed ({exc.code.value}).", code="ai_failed"
        ) from exc

    outcome = GenerationOutcome(
        model=result.model,
        prompt_version=PROMPT_VERSION,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
    )
    seen = {
        _normalise(p) for p in session.scalars(select(Question.prompt).where(Question.prompt != ""))
    }
    for index, draft in enumerate(result.value.questions[: data.count]):
        key = _normalise(draft.prompt)
        if key in seen:
            outcome.rejected.append({"index": index, "reason": "duplicate of an existing prompt"})
            continue
        candidate = qs.QuestionInput(
            question_type=data.question_type,
            prompt=draft.prompt,
            answer_spec=draft.answer_spec,
            origin=PracticeContentOrigin.AI_GENERATED,
            options=[qs.OptionInput(o.key, o.text) for o in draft.options],
            explanation=draft.explanation,
            difficulty=draft.difficulty,
            exam_slug=data.exam_slug,
            subject_slug=data.subject_slug,
            passage_id=passage.id if passage is not None else None,
            ai_model=f"{result.provider}:{result.model}"[:120],
            ai_prompt_version=PROMPT_VERSION,
        )
        try:
            with session.begin_nested():
                question = qs.create_question(session, candidate, author=requested_by)
                qs.submit_for_review(session, question.id)
        except AppError as exc:
            outcome.rejected.append({"index": index, "reason": exc.message})
            continue
        seen.add(key)
        outcome.accepted.append(question.id)
    audit_service.record(
        session,
        actor=requested_by,
        action="generation.questions",
        target_type="question_batch",
        target_id=PROMPT_VERSION,
        detail={
            "model": outcome.model,
            "accepted": [str(q) for q in outcome.accepted],
            "rejected": len(outcome.rejected),
        },
    )
    return outcome
