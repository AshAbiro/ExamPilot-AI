"""Authentication and role checks for the administrative API."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.api.deps import SessionDep, SettingsDep
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.models.enums import AdminRole
from app.services.admin_auth import AdminPrincipal, authenticate, require


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def get_admin(request: Request, session: SessionDep, settings: SettingsDep) -> AdminPrincipal:
    if settings.admin_api_local_only and not _is_loopback(
        request.client.host if request.client else None
    ):
        raise PermissionDeniedError("The administrative API accepts local connections only.")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        raise AuthenticationError
    principal = authenticate(session, token.strip())
    session.commit()  # records last_used_at
    return principal


def role(required: AdminRole) -> Callable[..., AdminPrincipal]:
    def dependency(principal: Annotated[AdminPrincipal, Depends(get_admin)]) -> AdminPrincipal:
        require(principal, required)
        return principal

    return dependency


Viewer = Annotated[AdminPrincipal, Depends(role(AdminRole.VIEWER))]
Reviewer = Annotated[AdminPrincipal, Depends(role(AdminRole.REVIEWER))]
Operator = Annotated[AdminPrincipal, Depends(role(AdminRole.OPERATOR))]
Admin = Annotated[AdminPrincipal, Depends(role(AdminRole.ADMIN))]
