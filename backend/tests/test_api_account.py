"""Learner accounts: registration, sign-in, sessions, profile, export and deletion."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.rate_limit import SlidingWindowLimiter
from app.models.account import User, UserProfile, UserSession
from app.models.enums import UserStatus
from app.services import auth_service
from tests.conftest import _client_for, make_settings

PASSWORD = "correct horse battery"


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _client_for(seeded_session, auth_rate_limit_per_minute=1000)


def _register(api: TestClient, email: str = "Learner@Example.org", **extra: Any) -> dict[str, Any]:
    body = {"email": email, "password": PASSWORD, "display_name": "Rumi", **extra}
    response = api.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _auth(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_register_normalises_email_and_stores_only_a_hash(
    api: TestClient, seeded_session: Session
) -> None:
    tokens = _register(api)
    assert tokens["user"]["email"] == "learner@example.org"
    user = seeded_session.scalars(select(User)).one()
    assert user.password_hash.startswith("scrypt$")
    assert PASSWORD not in user.password_hash
    session_row = seeded_session.scalars(select(UserSession)).one()
    assert tokens["refresh_token"] not in session_row.refresh_token_hash
    assert seeded_session.get(UserProfile, user.id) is not None


def test_duplicate_email_is_rejected_case_insensitively(api: TestClient) -> None:
    _register(api, "a@example.org")
    again = api.post(
        "/api/v1/auth/register",
        json={"email": "A@EXAMPLE.ORG", "password": PASSWORD, "display_name": "x"},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    ("password", "reason"),
    [("short", "at least"), ("  padded password  ", "spaces"), ("learner-secret-1", "e-mail")],
)
def test_weak_passwords_are_rejected(api: TestClient, password: str, reason: str) -> None:
    response = api.post(
        "/api/v1/auth/register",
        json={"email": "learner@example.org", "password": password, "display_name": "x"},
    )
    assert response.status_code == 422
    assert reason in response.json()["error"]["message"]


def test_login_and_me(api: TestClient) -> None:
    _register(api)
    tokens = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    ).json()
    me = api.get("/api/v1/me", headers=_auth(tokens))
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Rumi"
    assert me.json()["profile"]["current_level"] == "unknown"


def test_wrong_password_and_unknown_email_give_the_same_answer(api: TestClient) -> None:
    _register(api)
    wrong = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": "nope-nope-1"}
    )
    unknown = api.post(
        "/api/v1/auth/login", json={"email": "ghost@example.org", "password": PASSWORD}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_account_locks_after_repeated_failures(api: TestClient, seeded_session: Session) -> None:
    _register(api)
    for _ in range(5):
        api.post(
            "/api/v1/auth/login", json={"email": "learner@example.org", "password": "bad-pass-123"}
        )
    locked = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    )
    assert locked.status_code == 401
    assert locked.json()["error"]["code"] == "account_locked"
    user = seeded_session.scalars(select(User)).one()
    assert user.locked_until is not None


def test_requests_without_or_with_bad_tokens_are_refused(api: TestClient) -> None:
    tokens = _register(api)
    assert api.get("/api/v1/me").status_code == 401
    assert api.get("/api/v1/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    head, body, sig = tokens["access_token"].split(".")
    forged = f"{head}.{body}.{sig[:-2]}AA"
    assert api.get("/api/v1/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_expired_access_token_is_refused() -> None:
    settings = make_settings()
    now = datetime.now(UTC)
    token, _ = auth_service.issue_access_token(
        settings,
        user_id=auth_service.uuid.uuid4(),
        session_id=auth_service.uuid.uuid4(),
        now=now - timedelta(hours=1),
    )
    with pytest.raises(auth_service.AuthenticationError):
        auth_service.decode_access_token(settings, token, now=now)


def test_token_signed_with_another_secret_is_refused() -> None:
    now = datetime.now(UTC)
    ids = {"user_id": auth_service.uuid.uuid4(), "session_id": auth_service.uuid.uuid4()}
    token, _ = auth_service.issue_access_token(
        make_settings(auth_token_secret="a" * 40), now=now, **ids
    )
    with pytest.raises(auth_service.AuthenticationError):
        auth_service.decode_access_token(make_settings(auth_token_secret="b" * 40), token, now=now)


def test_refresh_rotates_and_replay_revokes_every_session(
    api: TestClient, seeded_session: Session
) -> None:
    first = _register(api)
    second = api.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    rotated = second.json()
    assert rotated["refresh_token"] != first["refresh_token"]
    # The old access token's session was rotated away.
    assert api.get("/api/v1/me", headers=_auth(first)).status_code == 401
    assert api.get("/api/v1/me", headers=_auth(rotated)).status_code == 200

    replay = api.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "refresh_token_reused"
    assert api.get("/api/v1/me", headers=_auth(rotated)).status_code == 401
    active = seeded_session.scalar(
        select(func.count()).select_from(UserSession).where(UserSession.revoked_at.is_(None))
    )
    assert active == 0


def test_logout_ends_only_that_session(api: TestClient) -> None:
    phone = _register(api)
    laptop = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    ).json()
    assert api.post("/api/v1/auth/logout", headers=_auth(phone)).status_code == 204
    assert api.get("/api/v1/me", headers=_auth(phone)).status_code == 401
    assert api.get("/api/v1/me", headers=_auth(laptop)).status_code == 200
    refreshed = api.post("/api/v1/auth/refresh", json={"refresh_token": phone["refresh_token"]})
    assert refreshed.status_code == 401


def test_disabled_account_cannot_use_its_tokens(api: TestClient, seeded_session: Session) -> None:
    tokens = _register(api)
    user = seeded_session.scalars(select(User)).one()
    user.status = UserStatus.DISABLED
    seeded_session.flush()
    assert api.get("/api/v1/me", headers=_auth(tokens)).status_code == 401
    login = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    )
    assert login.json()["error"]["code"] == "account_disabled"


def test_profile_update_validates_against_registries(api: TestClient) -> None:
    tokens = _register(api)
    future = (datetime.now(UTC).date() + timedelta(days=90)).isoformat()
    ok = api.patch(
        "/api/v1/me/profile",
        headers=_auth(tokens),
        json={
            "target_exam_slug": "ielts-academic",
            "target_exam_date": future,
            "target_band": "6.5",
            "current_level": "intermediate",
            "preferred_language": "bn",
            "daily_study_minutes": 45,
            "complete_onboarding": True,
        },
    )
    assert ok.status_code == 200, ok.text
    profile = ok.json()
    assert profile["target_exam_slug"] == "ielts-academic"
    assert profile["target_band"] == "6.5"
    assert profile["onboarding_completed_at"] is not None

    bad = [
        {"target_exam_slug": "no-such-exam"},
        {"target_band": "6.3"},
        {"target_band": "9.5"},
        {"daily_study_minutes": 1},
        {"target_exam_date": "2000-01-01"},
        {"subject_slugs": ["not-a-subject"]},
        {"current_level": None},
        {"unexpected": True},
    ]
    for body in bad:
        response = api.patch("/api/v1/me/profile", headers=_auth(tokens), json=body)
        assert response.status_code == 422, (body, response.text)


def test_password_change_signs_out_other_devices(api: TestClient) -> None:
    phone = _register(api)
    laptop = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    ).json()
    wrong = api.post(
        "/api/v1/me/password",
        headers=_auth(phone),
        json={"current_password": "not-it-at-all", "new_password": "a brand new phrase"},
    )
    assert wrong.status_code == 401
    changed = api.post(
        "/api/v1/me/password",
        headers=_auth(phone),
        json={"current_password": PASSWORD, "new_password": "a brand new phrase"},
    )
    assert changed.status_code == 204
    assert api.get("/api/v1/me", headers=_auth(phone)).status_code == 200
    assert api.get("/api/v1/me", headers=_auth(laptop)).status_code == 401
    relogin = api.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.org", "password": "a brand new phrase"},
    )
    assert relogin.status_code == 200


def test_export_contains_only_the_callers_data(api: TestClient) -> None:
    mine = _register(api, "me@example.org")
    _register(api, "someone@example.org")
    export = api.get("/api/v1/me/export", headers=_auth(mine))
    assert export.status_code == 200
    data = export.json()
    assert data["user"]["email"] == "me@example.org"
    assert "someone@example.org" not in export.text
    assert "password" not in export.text
    assert "refresh_token" not in export.text


def test_account_deletion_is_permanent_and_cascades(
    api: TestClient, seeded_session: Session
) -> None:
    tokens = _register(api)
    no_confirm = api.request(
        "DELETE", "/api/v1/me", headers=_auth(tokens), json={"password": PASSWORD, "confirm": False}
    )
    assert no_confirm.status_code == 422
    wrong = api.request(
        "DELETE",
        "/api/v1/me",
        headers=_auth(tokens),
        json={"password": "wrong-one-1", "confirm": True},
    )
    assert wrong.status_code == 401
    gone = api.request(
        "DELETE", "/api/v1/me", headers=_auth(tokens), json={"password": PASSWORD, "confirm": True}
    )
    assert gone.status_code == 204
    seeded_session.expire_all()
    assert seeded_session.scalar(select(func.count()).select_from(User)) == 0
    assert seeded_session.scalar(select(func.count()).select_from(UserSession)) == 0
    assert seeded_session.scalar(select(func.count()).select_from(UserProfile)) == 0
    assert api.get("/api/v1/me", headers=_auth(tokens)).status_code == 401


def test_sign_in_attempts_are_rate_limited_per_client(seeded_session: Session) -> None:
    client_gen = _client_for(seeded_session, auth_rate_limit_per_minute=3)
    client = next(client_gen)
    try:
        codes = [
            client.post(
                "/api/v1/auth/login", json={"email": "x@example.org", "password": "whatever-1"}
            ).status_code
            for _ in range(4)
        ]
        assert codes == [401, 401, 401, 429]
    finally:
        client_gen.close()


def test_sliding_window_frees_slots_as_time_passes() -> None:
    now = [0.0]
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=lambda: now[0])
    limiter.hit("k")
    limiter.hit("k")
    with pytest.raises(auth_service.AuthenticationError.__mro__[1]):  # AppError
        limiter.hit("k")
    now[0] = 61.0
    limiter.hit("k")  # the window moved on


def test_production_requires_a_strong_token_secret() -> None:
    with pytest.raises(ValueError, match="AUTH_TOKEN_SECRET"):
        make_settings(environment="production", auth_token_secret="too-short")
