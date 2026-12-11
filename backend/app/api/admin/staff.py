"""Admin API: learner accounts (admin role), analytics and the audit trail."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.admin.deps import Admin, Reviewer, Viewer
from app.api.deps import PageParamsDep, SessionDep
from app.models.account import User
from app.models.enums import UserStatus
from app.schemas.common import ERROR_RESPONSES, NOT_FOUND_RESPONSE, Page
from app.schemas.staff import (
    AuditEventOut,
    LearnerOut,
    LearnerStatusChange,
    OverviewOut,
    QuestionStatOut,
)
from app.services import analytics_service, audit_service, learner_admin_service

router = APIRouter(responses=ERROR_RESPONSES)


def _learner(user: User, submitted: int) -> LearnerOut:
    return LearnerOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        status=user.status,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        submitted_attempts=submitted,
    )


@router.get("/learners", response_model=Page[LearnerOut])
def list_learners(
    _: Admin,
    session: SessionDep,
    page_params: PageParamsDep,
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: UserStatus | None = None,
) -> Page[LearnerOut]:
    """Learner accounts. Personal data, so the admin role is required."""
    rows, total = learner_admin_service.list_learners(
        session,
        offset=page_params.offset,
        limit=page_params.page_size,
        search=search,
        status=status,
    )
    return Page[LearnerOut].build([_learner(u, n) for u, n in rows], total, page_params)


def _change(
    principal_actor: str, session: SessionDep, user_id: uuid.UUID, status: UserStatus, reason: str
) -> LearnerOut:
    user = learner_admin_service.set_status(
        session, user_id, status, actor=principal_actor, reason=reason
    )
    session.commit()
    return _learner(user, learner_admin_service.submitted_attempts(session, user.id))


@router.post("/learners/{user_id}/disable", response_model=LearnerOut, responses=NOT_FOUND_RESPONSE)
def disable_learner(
    principal: Admin, session: SessionDep, user_id: uuid.UUID, body: LearnerStatusChange
) -> LearnerOut:
    """Block sign-in and end every session at once."""
    return _change(principal.actor, session, user_id, UserStatus.DISABLED, body.reason)


@router.post("/learners/{user_id}/enable", response_model=LearnerOut, responses=NOT_FOUND_RESPONSE)
def enable_learner(
    principal: Admin, session: SessionDep, user_id: uuid.UUID, body: LearnerStatusChange
) -> LearnerOut:
    return _change(principal.actor, session, user_id, UserStatus.ACTIVE, body.reason)


@router.get("/analytics/overview", response_model=OverviewOut)
def analytics_overview(_: Viewer, session: SessionDep) -> OverviewOut:
    """Aggregate counts only; no learner is identifiable here."""
    return OverviewOut.model_validate(analytics_service.overview(session))


@router.get("/analytics/questions", response_model=list[QuestionStatOut])
def analytics_questions(
    _: Reviewer,
    session: SessionDep,
    min_responses: Annotated[int, Query(ge=1, le=10_000)] = 10,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[QuestionStatOut]:
    """How learners score on each approved question, lowest mean first."""
    stats = analytics_service.question_stats(session, min_responses=min_responses, limit=limit)
    return [QuestionStatOut.model_validate(s) for s in stats]


@router.get("/audit", response_model=Page[AuditEventOut])
def audit_events(
    _: Admin,
    session: SessionDep,
    page_params: PageParamsDep,
    target_type: Annotated[str | None, Query(max_length=40)] = None,
    target_id: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[AuditEventOut]:
    rows, total = audit_service.list_events(
        session,
        offset=page_params.offset,
        limit=page_params.page_size,
        target_type=target_type,
        target_id=target_id,
    )
    items = [AuditEventOut.model_validate(e) for e in rows]
    return Page[AuditEventOut].build(items, total, page_params)
