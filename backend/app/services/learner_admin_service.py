"""Staff management of learner accounts: look up, disable and re-enable.

Disabling takes effect at once: every session is revoked, and access tokens
already issued stop working because each request re-checks the account.
Every change is written to the audit trail with the staff member's reason.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.models.account import User
from app.models.attempt import Attempt
from app.models.enums import AttemptStatus, UserStatus
from app.services import audit_service
from app.services.auth_service import revoke_all_sessions

REASON_MIN, REASON_MAX = 3, 500


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_learners(
    session: Session,
    *,
    offset: int,
    limit: int,
    search: str | None = None,
    status: UserStatus | None = None,
) -> tuple[list[tuple[User, int]], int]:
    """Learners with their number of submitted attempts, newest accounts first."""
    query = select(User)
    if search:
        pattern = f"%{_escape_like(search.strip().lower())}%"
        query = query.where(
            or_(
                User.email.like(pattern, escape="\\"),
                func.lower(User.display_name).like(pattern, escape="\\"),
            )
        )
    if status is not None:
        query = query.where(User.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    submitted = (
        select(func.count())
        .where(Attempt.user_id == User.id, Attempt.status == AttemptStatus.SUBMITTED)
        .correlate(User)
        .scalar_subquery()
    )
    rows = session.execute(
        query.add_columns(submitted)
        .order_by(User.created_at.desc(), User.id)
        .offset(offset)
        .limit(limit)
    )
    return [(user, count) for user, count in rows], total


def submitted_attempts(session: Session, user_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count()).where(
                Attempt.user_id == user_id, Attempt.status == AttemptStatus.SUBMITTED
            )
        )
        or 0
    )


def set_status(
    session: Session,
    user_id: uuid.UUID,
    status: UserStatus,
    *,
    actor: str,
    reason: str,
    now: datetime | None = None,
) -> User:
    now = now or datetime.now(UTC)
    reason = reason.strip()
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        raise InvalidInputError(f"Give a reason of {REASON_MIN} to {REASON_MAX} characters.")
    user = session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise NotFoundError("Learner not found.")
    if user.status is status:
        raise ConflictError(f"The account is already {status.value}.")
    user.status = status
    revoked = 0
    if status is UserStatus.DISABLED:
        revoked = revoke_all_sessions(session, user.id, now=now)
    else:
        user.failed_login_count = 0
        user.locked_until = None
    audit_service.record(
        session,
        actor=actor,
        action="learner.disable" if status is UserStatus.DISABLED else "learner.enable",
        target_type="learner",
        target_id=user.id,
        detail={"reason": reason, "sessions_revoked": revoked},
    )
    session.flush()
    return user
