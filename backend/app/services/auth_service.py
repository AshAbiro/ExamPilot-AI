"""Learner registration, sign-in and session management (Phase 1.9).

* Passwords: scrypt (N=2**15, r=8, p=1, 16-byte salt), compared in constant time.
  Unknown e-mail addresses still run a dummy hash so timing does not reveal
  which accounts exist.
* Access tokens: short-lived, HMAC-SHA256 signed, carrying the user and session
  id. Every request also checks the session in the database, so sign-out,
  password change and account deletion take effect immediately.
* Refresh tokens: random 256-bit, stored only as SHA-256, rotated on every use.
  Presenting an already-rotated token revokes all of the user's sessions
  (replay of a stolen token).
* Lockout: after ``auth_max_failed_logins`` wrong passwords an account refuses
  sign-in for ``auth_lockout_minutes``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Final

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AuthenticationError, ConflictError, InvalidInputError
from app.models.account import User, UserProfile, UserSession
from app.models.enums import UserStatus

_SCRYPT_N: Final = 2**15
_SCRYPT_R: Final = 8
_SCRYPT_P: Final = 1
_SCRYPT_MAXMEM: Final = 64 * 1024 * 1024
_TOKEN_VERSION: Final = "v1"  # noqa: S105 - token format version, not a secret
REFRESH_PREFIX: Final = "epr_"
MIN_PASSWORD_LENGTH: Final = 10
MAX_PASSWORD_LENGTH: Final = 256
_EMAIL_RE: Final = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_GENERIC_LOGIN_ERROR: Final = "The e-mail address or password is incorrect."


# ---------------------------------------------------------------- passwords


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_SCRYPT_MAXMEM,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


def validate_password(password: str, *, email: str = "") -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidInputError(
            f"The password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise InvalidInputError(
            f"The password must be at most {MAX_PASSWORD_LENGTH} characters long."
        )
    if password.strip() != password or not password.strip():
        raise InvalidInputError("The password must not start or end with spaces.")
    local_part = email.split("@", 1)[0].lower() if email else ""
    if len(local_part) >= 4 and local_part in password.lower():
        raise InvalidInputError("The password must not contain your e-mail name.")


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    if len(value) > 254 or not _EMAIL_RE.match(value):
        raise InvalidInputError("Enter a valid e-mail address.")
    return value


# ---------------------------------------------------------------- access tokens

_PROCESS_SECRET: Final = secrets.token_bytes(32)


def _signing_key(settings: Settings) -> bytes:
    secret = settings.auth_token_secret.get_secret_value() if settings.auth_token_secret else ""
    if secret:
        return secret.encode("utf-8")
    # Unset or empty: development/test only (production refuses to start without a secret).
    return _PROCESS_SECRET


def issue_access_token(
    settings: Settings, *, user_id: uuid.UUID, session_id: uuid.UUID, now: datetime
) -> tuple[str, datetime]:
    expires_at = now + timedelta(minutes=settings.auth_access_token_minutes)
    payload = {"sub": str(user_id), "sid": str(session_id), "exp": int(expires_at.timestamp())}
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{_TOKEN_VERSION}.{body}"
    sig = hmac.new(_signing_key(settings), signing_input.encode("ascii"), hashlib.sha256)
    return f"{signing_input}.{_b64(sig.digest())}", expires_at


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID


def decode_access_token(settings: Settings, token: str, *, now: datetime) -> AccessClaims:
    """Verify signature and expiry. Raises AuthenticationError on any problem."""
    invalid = AuthenticationError("The access token is invalid or has expired.")
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != _TOKEN_VERSION:
        raise invalid
    signing_input = f"{parts[0]}.{parts[1]}"
    expected = hmac.new(_signing_key(settings), signing_input.encode("ascii"), hashlib.sha256)
    try:
        if not hmac.compare_digest(_unb64(parts[2]), expected.digest()):
            raise invalid
        payload = json.loads(_unb64(parts[1]))
        exp = int(payload["exp"])
        claims = AccessClaims(uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise invalid from exc
    if exp <= int(now.timestamp()):
        raise invalid
    return claims


# ---------------------------------------------------------------- sessions


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    user: User


def _new_session(
    session: Session,
    settings: Settings,
    user: User,
    *,
    now: datetime,
    user_agent: str | None,
    previous_hash: str | None = None,
) -> IssuedTokens:
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    row = UserSession(
        user_id=user.id,
        refresh_token_hash=_hash_refresh(refresh),
        previous_token_hash=previous_hash,
        created_at=now,
        expires_at=now + timedelta(days=settings.auth_refresh_token_days),
        last_used_at=now,
        user_agent=(user_agent or "")[:200] or None,
    )
    session.add(row)
    session.flush()
    access, access_exp = issue_access_token(settings, user_id=user.id, session_id=row.id, now=now)
    return IssuedTokens(access, access_exp, refresh, row.expires_at, user)


def register(
    session: Session,
    settings: Settings,
    *,
    email: str,
    password: str,
    display_name: str,
    user_agent: str | None = None,
    now: datetime | None = None,
) -> IssuedTokens:
    now = now or datetime.now(UTC)
    email = normalize_email(email)
    name = display_name.strip()
    if not name or len(name) > 80:
        raise InvalidInputError("Enter a display name of 1 to 80 characters.")
    validate_password(password, email=email)
    user = User(email=email, display_name=name, password_hash=hash_password(password))
    user.password_changed_at = now
    try:
        with session.begin_nested():
            session.add(user)
            session.flush()
    except IntegrityError as exc:
        raise ConflictError("An account with this e-mail address already exists.") from exc
    session.add(UserProfile(user_id=user.id))
    return _new_session(session, settings, user, now=now, user_agent=user_agent)


def login(
    session: Session,
    settings: Settings,
    *,
    email: str,
    password: str,
    user_agent: str | None = None,
    now: datetime | None = None,
) -> IssuedTokens:
    now = now or datetime.now(UTC)
    try:
        email = normalize_email(email)
    except InvalidInputError as exc:
        raise AuthenticationError(_GENERIC_LOGIN_ERROR) from exc
    user = session.scalars(select(User).where(User.email == email).with_for_update()).first()
    if user is None:
        verify_password(password, _dummy_hash())  # equalise timing
        raise AuthenticationError(_GENERIC_LOGIN_ERROR)
    if user.locked_until is not None and user.locked_until > now:
        raise AuthenticationError(
            "Too many failed sign-in attempts. Try again later.", code="account_locked"
        )
    if not verify_password(password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.auth_max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
            user.failed_login_count = 0
        session.flush()
        raise AuthenticationError(_GENERIC_LOGIN_ERROR)
    if user.status is not UserStatus.ACTIVE:
        raise AuthenticationError("This account is disabled.", code="account_disabled")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    return _new_session(session, settings, user, now=now, user_agent=user_agent)


def revoke_all_sessions(session: Session, user_id: uuid.UUID, *, now: datetime) -> int:
    revoked = session.scalars(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
        .returning(UserSession.id)
    ).all()
    return len(revoked)


def refresh(
    session: Session,
    settings: Settings,
    *,
    refresh_token: str,
    user_agent: str | None = None,
    now: datetime | None = None,
) -> IssuedTokens:
    now = now or datetime.now(UTC)
    token_hash = _hash_refresh(refresh_token)
    current = session.scalars(
        select(UserSession).where(UserSession.refresh_token_hash == token_hash).with_for_update()
    ).first()
    if current is None or current.revoked_at is not None:
        # A token that was already exchanged for a newer one is being presented again:
        # either it was stolen or replayed. Sign the user out everywhere.
        successor = session.scalars(
            select(UserSession).where(UserSession.previous_token_hash == token_hash)
        ).first()
        if successor is not None:
            revoke_all_sessions(session, successor.user_id, now=now)
            session.commit()  # the revocation must survive the error response
            raise AuthenticationError(
                "This sign-in was already used; all sessions were signed out for safety.",
                code="refresh_token_reused",
            )
        raise AuthenticationError("The session is invalid or has expired.")
    if current.expires_at <= now:
        raise AuthenticationError("The session is invalid or has expired.")
    user = session.get(User, current.user_id)
    if user is None or user.status is not UserStatus.ACTIVE:
        raise AuthenticationError("The session is invalid or has expired.")
    current.revoked_at = now
    session.flush()
    return _new_session(
        session,
        settings,
        user,
        now=now,
        user_agent=user_agent or current.user_agent,
        previous_hash=token_hash,
    )


def logout(session: Session, *, user_id: uuid.UUID, session_id: uuid.UUID, now: datetime) -> None:
    row = session.get(UserSession, session_id)
    if row is not None and row.user_id == user_id and row.revoked_at is None:
        row.revoked_at = now
        session.flush()


def authenticate(session: Session, settings: Settings, token: str, *, now: datetime) -> User:
    """Resolve a bearer access token to an active user with a live session."""
    claims = decode_access_token(settings, token, now=now)
    row = session.get(UserSession, claims.session_id)
    if (
        row is None
        or row.user_id != claims.user_id
        or row.revoked_at is not None
        or row.expires_at <= now
    ):
        raise AuthenticationError("The session is invalid or has expired.")
    user = session.get(User, claims.user_id)
    if user is None or user.status is not UserStatus.ACTIVE:
        raise AuthenticationError("The session is invalid or has expired.")
    return user


@dataclass(frozen=True, slots=True)
class CurrentUser:
    user: User
    session_id: uuid.UUID


def change_password(
    session: Session,
    user: User,
    *,
    current_password: str,
    new_password: str,
    keep_session_id: uuid.UUID,
    now: datetime | None = None,
) -> None:
    now = now or datetime.now(UTC)
    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError("The current password is incorrect.")
    validate_password(new_password, email=user.email)
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    session.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.id != keep_session_id,
        )
        .values(revoked_at=now)
    )
    session.flush()


def delete_account(session: Session, user: User, *, password: str) -> None:
    """Permanently delete the account; sessions and profile cascade in the database."""
    if not verify_password(password, user.password_hash):
        raise AuthenticationError("The password is incorrect.")
    session.delete(user)
    session.flush()
