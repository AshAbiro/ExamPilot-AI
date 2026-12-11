"""Learner profile (onboarding preferences) and personal-data export."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import InvalidInputError
from app.models.account import User, UserProfile, UserSession
from app.models.attempt import Attempt
from app.models.exam import Exam, Subject
from app.models.tutor import TutorRequest
from app.models.writing import WritingSubmission
from app.schemas.account import AccountExport, ProfileOut, ProfileUpdate, UserOut


def get_profile(session: Session, user: User) -> UserProfile:
    profile = session.get(UserProfile, user.id)
    if profile is None:  # accounts created before profiles existed
        profile = UserProfile(user_id=user.id)
        session.add(profile)
        session.flush()
    return profile


def profile_out(session: Session, profile: UserProfile) -> ProfileOut:
    exam_slug = None
    if profile.target_exam_id is not None:
        exam_slug = session.scalar(select(Exam.slug).where(Exam.id == profile.target_exam_id))
    return ProfileOut(
        target_exam_slug=exam_slug,
        target_exam_date=profile.target_exam_date,
        target_band=profile.target_band,
        current_level=profile.current_level,
        preferred_language=profile.preferred_language,
        daily_study_minutes=profile.daily_study_minutes,
        subject_slugs=list(profile.subject_slugs or []),
        notify_study_reminders=profile.notify_study_reminders,
        notify_product_updates=profile.notify_product_updates,
        onboarding_completed_at=profile.onboarding_completed_at,
    )


def _set_target_exam(session: Session, profile: UserProfile, slug: str | None) -> None:
    if slug is None:
        profile.target_exam_id = None
        return
    exam_id = session.scalar(select(Exam.id).where(Exam.slug == slug))
    if exam_id is None:
        raise InvalidInputError(f"Unknown exam '{slug}'.")
    profile.target_exam_id = exam_id


def _set_subjects(session: Session, profile: UserProfile, subjects: list[str] | None) -> None:
    slugs = sorted(set(subjects or []))
    known = set(session.scalars(select(Subject.slug).where(Subject.slug.in_(slugs))))
    unknown = [s for s in slugs if s not in known]
    if unknown:
        raise InvalidInputError("Unknown subjects: " + ", ".join(unknown) + ".")
    profile.subject_slugs = slugs


_CLEARABLE = (
    "target_band",
    "daily_study_minutes",
    "notify_study_reminders",
    "notify_product_updates",
)
_REQUIRED = ("current_level", "preferred_language")


def update_profile(
    session: Session, user: User, update: ProfileUpdate, *, now: datetime | None = None
) -> UserProfile:
    now = now or datetime.now(UTC)
    profile = get_profile(session, user)
    sent = update.model_fields_set
    if "display_name" in sent:
        name = (update.display_name or "").strip()
        if not name:
            raise InvalidInputError("The display name cannot be empty.")
        user.display_name = name
    if "target_exam_slug" in sent:
        _set_target_exam(session, profile, update.target_exam_slug)
    if "target_exam_date" in sent:
        if update.target_exam_date is not None and update.target_exam_date < now.date():
            raise InvalidInputError("The target exam date cannot be in the past.")
        profile.target_exam_date = update.target_exam_date
    if "subject_slugs" in sent:
        _set_subjects(session, profile, update.subject_slugs)
    for field in (f for f in _CLEARABLE if f in sent):
        setattr(profile, field, getattr(update, field))
    for field in (f for f in _REQUIRED if f in sent):
        value = getattr(update, field)
        if value is None:
            raise InvalidInputError(f"'{field}' cannot be cleared.")
        setattr(profile, field, value)
    if update.complete_onboarding and profile.onboarding_completed_at is None:
        profile.onboarding_completed_at = now
    session.flush()
    return profile


def export_account(session: Session, user: User, *, now: datetime | None = None) -> AccountExport:
    sessions: list[dict[str, Any]] = [
        {
            "created_at": row.created_at.isoformat(),
            "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
            "expires_at": row.expires_at.isoformat(),
            "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
            "user_agent": row.user_agent,
        }
        for row in session.scalars(
            select(UserSession)
            .where(UserSession.user_id == user.id)
            .order_by(UserSession.created_at)
        )
    ]
    return AccountExport(
        exported_at=now or datetime.now(UTC),
        user=UserOut.model_validate(user),
        profile=profile_out(session, get_profile(session, user)),
        sessions=sessions,
        attempts=_export_attempts(session, user),
        writing=_export_writing(session, user),
        tutor_usage=_export_tutor_usage(session, user),
    )


def _export_attempts(session: Session, user: User) -> list[dict[str, Any]]:
    attempts = session.scalars(
        select(Attempt).where(Attempt.user_id == user.id).order_by(Attempt.started_at)
    )
    return [
        {
            "id": str(a.id),
            "mode": a.mode.value,
            "status": a.status.value,
            "started_at": a.started_at.isoformat(),
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
            "score_points": str(a.score_points) if a.score_points is not None else None,
            "max_points": a.max_points,
            "items": [
                {
                    "position": i.position,
                    "question_id": str(i.question_id),
                    "response": i.response,
                    "score_fraction": str(i.score_fraction)
                    if i.score_fraction is not None
                    else None,
                }
                for i in a.items
            ],
        }
        for a in attempts
    ]


def _export_writing(session: Session, user: User) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(WritingSubmission)
        .where(WritingSubmission.user_id == user.id)
        .order_by(WritingSubmission.started_at)
    )
    return [
        {
            "id": str(s.id),
            "task_id": str(s.task_id),
            "task_title": s.task.title,
            "status": s.status.value,
            "body": s.body,
            "word_count": s.word_count,
            "started_at": s.started_at.isoformat(),
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            "feedback": (
                {
                    "created_at": s.feedback.created_at.isoformat(),
                    "overall": s.feedback.overall,
                    "comments": s.feedback.comments,
                    "estimated_band": (
                        str(s.feedback.estimated_band)
                        if s.feedback.estimated_band is not None
                        else None
                    ),
                }
                if s.feedback is not None
                else None
            ),
        }
        for s in rows
    ]


def _export_tutor_usage(session: Session, user: User) -> list[dict[str, Any]]:
    """Usage records only: the tutor never stores conversation text."""
    rows = session.scalars(
        select(TutorRequest)
        .where(TutorRequest.user_id == user.id)
        .order_by(TutorRequest.created_at)
    )
    return [
        {
            "created_at": r.created_at.isoformat(),
            "attempt_item_id": str(r.attempt_item_id) if r.attempt_item_id else None,
            "provider": r.provider,
            "model": r.model,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
        }
        for r in rows
    ]
