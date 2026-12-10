"""Administrative API: off by default, local-only, bearer tokens, role checks."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.main import create_app
from app.models.discovery import AdminApiToken
from app.models.enums import AdminRole
from app.models.resource import ResourceRecord, Source
from app.services import admin_auth
from tests.conftest import make_settings
from tests.discovery_support import IELTS, configure_source, session_factory_for

LOOPBACK = ("127.0.0.1", 50000)


def _app_client(
    session: Session, *, client_addr: tuple[str, int] = LOOPBACK, **settings: Any
) -> Iterator[TestClient]:
    app = create_app(make_settings(**settings))

    def _override() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = _override
    with TestClient(app, raise_server_exceptions=False, client=client_addr) as client:
        # Services that open their own sessions must also stay inside the test transaction.
        app.state.session_factory = session_factory_for(session)
        yield client


@pytest.fixture
def admin_client(seeded_session: Session) -> Iterator[TestClient]:
    yield from _app_client(seeded_session, admin_api_enabled=True)


def _token(session: Session, role: AdminRole, name: str | None = None) -> dict[str, str]:
    _, secret = admin_auth.create_token(
        session, name=name or f"test-{role.value}", role=role, created_by="test"
    )
    session.flush()
    return {"Authorization": f"Bearer {secret}"}


def test_admin_api_is_not_mounted_by_default(client: TestClient) -> None:
    assert client.get("/api/v1/admin/me").status_code == 404
    spec = client.get("/openapi.json").json()
    assert not any(path.startswith("/api/v1/admin") for path in spec["paths"])


def test_admin_api_rejects_remote_clients(seeded_session: Session) -> None:
    headers = _token(seeded_session, AdminRole.ADMIN)
    for client in _app_client(
        seeded_session, client_addr=("203.0.113.9", 1234), admin_api_enabled=True
    ):
        response = client.get("/api/v1/admin/me", headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


def test_production_refuses_remote_admin_api() -> None:
    with pytest.raises(ValidationError):
        make_settings(environment="production", admin_api_enabled=True, admin_api_local_only=False)


@pytest.mark.parametrize(
    "header",
    [None, "Basic dXNlcjpwYXNz", "Bearer ", "Bearer epa_not-a-real-token", "Bearer x"],
)
def test_missing_or_invalid_credentials_are_401(
    admin_client: TestClient, header: str | None
) -> None:
    headers = {"Authorization": header} if header else {}
    response = admin_client.get("/api/v1/admin/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_tokens_are_stored_hashed_and_identify_the_caller(
    admin_client: TestClient, seeded_session: Session
) -> None:
    headers = _token(seeded_session, AdminRole.VIEWER, "viewer-1")
    secret = headers["Authorization"].removeprefix("Bearer ")
    assert secret.startswith("epa_")
    stored = seeded_session.scalars(
        select(AdminApiToken).where(AdminApiToken.name == "viewer-1")
    ).one()
    assert stored.token_hash != secret
    assert stored.token_hash == admin_auth.hash_token(secret)
    body = admin_client.get("/api/v1/admin/me", headers=headers).json()
    assert body == {"name": "viewer-1", "role": "viewer"}


def test_revoked_and_expired_tokens_are_refused(
    admin_client: TestClient, seeded_session: Session
) -> None:
    revoked = _token(seeded_session, AdminRole.ADMIN, "to-revoke")
    admin_auth.revoke_token(seeded_session, "to-revoke")
    seeded_session.flush()
    assert admin_client.get("/api/v1/admin/me", headers=revoked).status_code == 401

    _, secret = admin_auth.create_token(
        seeded_session,
        name="short-lived",
        role=AdminRole.ADMIN,
        created_by="test",
        expires_at=datetime.now(UTC) + timedelta(seconds=1),
    )
    token = seeded_session.scalars(
        select(AdminApiToken).where(AdminApiToken.name == "short-lived")
    ).one()
    token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    seeded_session.flush()
    response = admin_client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {secret}"})
    assert response.status_code == 401


def test_roles_are_enforced(admin_client: TestClient, seeded_session: Session) -> None:
    viewer = _token(seeded_session, AdminRole.VIEWER)
    reviewer = _token(seeded_session, AdminRole.REVIEWER)
    operator = _token(seeded_session, AdminRole.OPERATOR)
    configure_source(seeded_session)

    assert admin_client.get("/api/v1/admin/stats", headers=viewer).status_code == 200
    enable = "/api/v1/admin/sources/ielts-official/discovery/enable"
    assert admin_client.post(enable, headers=viewer).status_code == 403
    assert admin_client.post(enable, headers=reviewer).status_code == 403
    response = admin_client.post(enable, headers=operator)
    assert response.status_code == 200
    assert response.json()["discovery_enabled"] is True

    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    review = {"new_status": "pending_review", "notes": "first look"}
    url = f"/api/v1/admin/resources/{record.id}/review"
    assert admin_client.post(url, json=review, headers=viewer).status_code == 403
    assert admin_client.post(url, json=review, headers=reviewer).status_code == 200


def test_stats_are_real_counts(admin_client: TestClient, seeded_session: Session) -> None:
    body = admin_client.get(
        "/api/v1/admin/stats", headers=_token(seeded_session, AdminRole.VIEWER)
    ).json()
    sources = seeded_session.scalars(select(Source)).all()
    assert body["registered_sources"] == len(sources)
    assert body["resource_records"] == 4
    assert body["publicly_visible_resources"] == 0
    assert body["sources_discovery_enabled"] == 0


def test_queue_job_and_refuse_commercial(admin_client: TestClient, seeded_session: Session) -> None:
    operator = _token(seeded_session, AdminRole.OPERATOR)
    configure_source(seeded_session)
    queued = admin_client.post(
        "/api/v1/admin/sources/ielts-official/jobs",
        json={"dry_run": True, "max_pages": 5},
        headers=operator,
    )
    assert queued.status_code == 202
    assert queued.json()["status"] == "queued"
    again = admin_client.post(
        "/api/v1/admin/sources/ielts-official/jobs", json={}, headers=operator
    )
    assert again.status_code == 409

    commercial = seeded_session.scalars(
        select(Source).where(Source.category == "commercial_platform")
    ).first()
    assert commercial is not None
    refused = admin_client.post(
        f"/api/v1/admin/sources/{commercial.slug}/jobs", json={}, headers=operator
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "discovery_not_permitted"


def test_manual_registration_endpoint(admin_client: TestClient, seeded_session: Session) -> None:
    operator = _token(seeded_session, AdminRole.OPERATOR)
    configure_source(seeded_session)
    url = "/api/v1/admin/sources/ielts-official/resources"
    created = admin_client.post(
        url, json={"url": f"{IELTS}/manual", "title": "Manual entry"}, headers=operator
    )
    assert created.status_code == 201, created.text
    assert created.json()["created"] == 1
    foreign = admin_client.post(
        url, json={"url": "https://elsewhere.example/x", "title": "Foreign"}, headers=operator
    )
    assert foreign.status_code == 409
    unknown_field = admin_client.post(
        url,
        json={"url": f"{IELTS}/m2", "title": "T", "verification_status": "approved"},
        headers=operator,
    )
    assert unknown_field.status_code == 422  # rights/review fields cannot be smuggled in
