"""Administrator API tokens.

Tokens are random 256-bit secrets shown once at creation; only their SHA-256
hash is stored. Roles are ordered: viewer < reviewer < operator < admin.

* viewer   - read internal discovery state (sources, runs, jobs, changes).
* reviewer - record licence evidence, review resources and change events,
             set permissions (grants still require evidence).
* operator - run discovery, manage jobs, enable/disable/suspend sources.
* admin    - everything, including token management.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError, ConflictError, NotFoundError, PermissionDeniedError
from app.models.discovery import AdminApiToken
from app.models.enums import AdminRole

TOKEN_PREFIX: Final = "epa_"  # noqa: S105 - a public prefix, not a secret
ROLE_RANK: Final[dict[AdminRole, int]] = {
    AdminRole.VIEWER: 1,
    AdminRole.REVIEWER: 2,
    AdminRole.OPERATOR: 3,
    AdminRole.ADMIN: 4,
}


@dataclass(frozen=True, slots=True)
class AdminPrincipal:
    token_id: str
    name: str
    role: AdminRole

    def has(self, required: AdminRole) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[required]

    @property
    def actor(self) -> str:
        """Identifier written to audit fields."""
        return f"token:{self.name}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_token(
    session: Session,
    *,
    name: str,
    role: AdminRole,
    created_by: str,
    expires_at: datetime | None = None,
) -> tuple[AdminApiToken, str]:
    """Create a token. Returns the row and the plaintext token (shown once)."""
    name = name.strip()
    if not name:
        raise ConflictError("A token name is required.")
    if session.scalars(select(AdminApiToken).where(AdminApiToken.name == name)).first():
        raise ConflictError(f"A token named '{name}' already exists.")
    plaintext = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = AdminApiToken(
        name=name,
        token_hash=hash_token(plaintext),
        role=role,
        created_by=created_by[:120],
        expires_at=expires_at,
    )
    session.add(row)
    session.flush()
    return row, plaintext


def revoke_token(session: Session, name: str, now: datetime | None = None) -> AdminApiToken:
    row = session.scalars(select(AdminApiToken).where(AdminApiToken.name == name)).one_or_none()
    if row is None:
        raise NotFoundError(f"No token named '{name}'.")
    if row.revoked_at is None:
        row.revoked_at = now or datetime.now(UTC)
    return row


def authenticate(
    session: Session, token: str | None, now: datetime | None = None
) -> AdminPrincipal:
    """Resolve a bearer token. Every failure gives the same message."""
    if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        raise AuthenticationError
    row = session.scalars(
        select(AdminApiToken).where(AdminApiToken.token_hash == hash_token(token))
    ).one_or_none()
    now = now or datetime.now(UTC)
    if (
        row is None
        or row.revoked_at is not None
        or (row.expires_at is not None and row.expires_at <= now)
    ):
        raise AuthenticationError
    row.last_used_at = now
    return AdminPrincipal(token_id=str(row.id), name=row.name, role=row.role)


def require(principal: AdminPrincipal, role: AdminRole) -> None:
    if not principal.has(role):
        raise PermissionDeniedError(f"This operation requires the '{role.value}' role.")
