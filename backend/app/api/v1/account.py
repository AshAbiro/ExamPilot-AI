"""Learner accounts: registration, sign-in, sessions, profile, export, deletion.

Every ``/me`` route acts only on the signed-in user, identified by the bearer
access token; there are no user ids in these URLs, so one learner cannot name
another learner's data.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import SessionDep, SettingsDep
from app.core.errors import AuthenticationError, InvalidInputError
from app.core.rate_limit import SlidingWindowLimiter
from app.schemas.account import (
    AccountExport,
    ChangePasswordRequest,
    DeleteAccountRequest,
    LoginRequest,
    MeResponse,
    ProfileOut,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.schemas.progress import ProgressOut
from app.schemas.study_plan import PlanRules, StudyPlanOut
from app.services import auth_service, profile_service, progress_service, study_plan_service
from app.services.auth_service import CurrentUser, IssuedTokens

router = APIRouter(tags=["account"])


def _rate_limit(request: Request, settings: SettingsDep) -> None:
    limiter: SlidingWindowLimiter | None = getattr(request.app.state, "auth_limiter", None)
    if limiter is None:
        limiter = SlidingWindowLimiter(limit=settings.auth_rate_limit_per_minute)
        request.app.state.auth_limiter = limiter
    host = request.client.host if request.client else "unknown"
    limiter.hit(f"{request.url.path}:{host}")


RateLimited = Annotated[None, Depends(_rate_limit)]


def current_user(request: Request, session: SessionDep, settings: SettingsDep) -> CurrentUser:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("Sign in to continue.")
    now = datetime.now(UTC)
    user = auth_service.authenticate(session, settings, token.strip(), now=now)
    claims = auth_service.decode_access_token(settings, token.strip(), now=now)
    return CurrentUser(user=user, session_id=claims.session_id)


Me = Annotated[CurrentUser, Depends(current_user)]


def _tokens(issued: IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=issued.access_token,
        access_expires_at=issued.access_expires_at,
        refresh_token=issued.refresh_token,
        refresh_expires_at=issued.refresh_expires_at,
        user=UserOut.model_validate(issued.user),
    )


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    _: RateLimited,
) -> TokenResponse:
    issued = auth_service.register(
        session,
        settings,
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        user_agent=request.headers.get("user-agent"),
    )
    session.commit()
    return _tokens(issued)


@router.post("/auth/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    _: RateLimited,
) -> TokenResponse:
    try:
        issued = auth_service.login(
            session,
            settings,
            email=body.email,
            password=body.password,
            user_agent=request.headers.get("user-agent"),
        )
    except AuthenticationError:
        session.commit()  # keep the failed-attempt counter / lockout
        raise
    session.commit()
    return _tokens(issued)


@router.post("/auth/refresh", response_model=TokenResponse)
def refresh(
    body: RefreshRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    _: RateLimited,
) -> TokenResponse:
    issued = auth_service.refresh(
        session,
        settings,
        refresh_token=body.refresh_token,
        user_agent=request.headers.get("user-agent"),
    )
    session.commit()
    return _tokens(issued)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(me: Me, session: SessionDep) -> Response:
    auth_service.logout(
        session, user_id=me.user.id, session_id=me.session_id, now=datetime.now(UTC)
    )
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(me: Me, session: SessionDep) -> Response:
    auth_service.revoke_all_sessions(session, me.user.id, now=datetime.now(UTC))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/progress", response_model=ProgressOut)
def get_progress(me: Me, session: SessionDep) -> ProgressOut:
    """Practice results from the learner's submitted attempts (not official scores)."""
    return progress_service.progress(session, me.user)


@router.get("/me/study-plan", response_model=StudyPlanOut)
def get_study_plan(
    me: Me,
    session: SessionDep,
    utc_offset_minutes: Annotated[int, Query(ge=-720, le=840)] = 0,
) -> StudyPlanOut:
    """Mistake review, weak areas and next steps from the learner's submitted attempts."""
    plan = study_plan_service.study_plan(session, me.user, utc_offset_minutes=utc_offset_minutes)
    rules = PlanRules(
        review_intervals_days=list(study_plan_service.REVIEW_INTERVALS_DAYS),
        mastered_after_correct_in_a_row=study_plan_service.MASTERED_STREAK,
        weak_min_questions=study_plan_service.WEAK_MIN_QUESTIONS,
        weak_below_percent=study_plan_service.WEAK_BELOW_PERCENT,
    )
    return StudyPlanOut.model_validate({**asdict(plan), "rules": rules})


@router.get("/me", response_model=MeResponse)
def get_me(me: Me, session: SessionDep) -> MeResponse:
    profile = profile_service.get_profile(session, me.user)
    session.commit()
    return MeResponse(
        user=UserOut.model_validate(me.user),
        profile=profile_service.profile_out(session, profile),
    )


@router.patch("/me/profile", response_model=ProfileOut)
def update_profile(body: ProfileUpdate, me: Me, session: SessionDep) -> ProfileOut:
    profile = profile_service.update_profile(session, me.user, body)
    session.commit()
    return profile_service.profile_out(session, profile)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: ChangePasswordRequest, me: Me, session: SessionDep) -> Response:
    auth_service.change_password(
        session,
        me.user,
        current_password=body.current_password,
        new_password=body.new_password,
        keep_session_id=me.session_id,
    )
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/export", response_model=AccountExport)
def export_me(me: Me, session: SessionDep) -> AccountExport:
    return profile_service.export_account(session, me.user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(body: DeleteAccountRequest, me: Me, session: SessionDep) -> Response:
    if not body.confirm:
        raise InvalidInputError("Set 'confirm' to true to delete the account permanently.")
    auth_service.delete_account(session, me.user, password=body.password)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
