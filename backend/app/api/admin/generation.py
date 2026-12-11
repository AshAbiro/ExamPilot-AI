"""Admin API: AI-drafted questions, which always go to independent review."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.admin.deps import Reviewer
from app.api.deps import GatewayDep, SessionDep, get_gateway
from app.models.enums import QuestionType
from app.models.exam import SLUG_PATTERN
from app.schemas.common import ERROR_RESPONSES
from app.services import generation_service

router = APIRouter(prefix="/generation", responses=ERROR_RESPONSES)

__all__ = ["get_gateway", "router"]


Slug = Annotated[str | None, Field(pattern=SLUG_PATTERN, max_length=80)]


class GenerationIn(BaseModel):
    question_type: QuestionType
    count: Annotated[int, Field(ge=1, le=generation_service.MAX_BATCH)] = 5
    exam_slug: Slug = None
    subject_slug: Slug = None
    topic_hint: Annotated[str | None, Field(max_length=300)] = None
    difficulty: Annotated[int, Field(ge=1, le=5)] = 3
    passage_id: uuid.UUID | None = None


class GenerationOut(BaseModel):
    """Accepted drafts are pending review; a different reviewer must approve each one."""

    model: str
    prompt_version: str
    accepted_question_ids: list[uuid.UUID]
    rejected: list[dict[str, Any]]
    input_tokens: int | None
    output_tokens: int | None


@router.post("/questions", response_model=GenerationOut, status_code=status.HTTP_201_CREATED)
def generate_questions(
    principal: Reviewer, session: SessionDep, gateway: GatewayDep, body: GenerationIn
) -> GenerationOut:
    outcome = generation_service.generate_questions(
        session,
        gateway,
        generation_service.GenerationRequest(**body.model_dump()),
        requested_by=principal.actor,
    )
    session.commit()
    return GenerationOut(
        model=outcome.model,
        prompt_version=outcome.prompt_version,
        accepted_question_ids=outcome.accepted,
        rejected=outcome.rejected,
        input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens,
    )
