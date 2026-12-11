"""/api/v1/tutor: grounded AI explanations of answers the learner can already see."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path

from app.api.deps import GatewayDep, SessionDep, SettingsDep
from app.api.v1.account import Me
from app.schemas.common import ERROR_RESPONSES
from app.schemas.tutor import TutorAnswerOut, TutorAsk, TutorStatusOut
from app.services import tutor_service

router = APIRouter(prefix="/tutor", tags=["tutor"], responses=ERROR_RESPONSES)


@router.get("/status", summary="Whether the AI tutor is available, and today's usage")
def tutor_status(me: Me, session: SessionDep, settings: SettingsDep) -> TutorStatusOut:
    result = tutor_service.status(
        session,
        me.user,
        available=settings.ai_provider != "none",
        daily_limit=settings.tutor_daily_limit,
        now=datetime.now(UTC),
    )
    return TutorStatusOut(**asdict(result))


@router.post(
    "/attempts/{attempt_id}/items/{position}/explain",
    summary="Explain a question whose answer is already revealed",
)
def explain(
    attempt_id: uuid.UUID,
    position: Annotated[int, Path(ge=1, le=500)],
    body: TutorAsk,
    me: Me,
    session: SessionDep,
    settings: SettingsDep,
    gateway: GatewayDep,
) -> TutorAnswerOut:
    answer = tutor_service.explain(
        session,
        gateway,
        me.user,
        attempt_id=attempt_id,
        position=position,
        learner_question=body.question,
        daily_limit=settings.tutor_daily_limit,
        now=datetime.now(UTC),
    )
    return TutorAnswerOut(**asdict(answer))
