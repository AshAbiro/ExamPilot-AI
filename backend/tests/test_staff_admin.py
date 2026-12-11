"""Staff admin: learner accounts, analytics from real rows, append-only audit trail."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models.audit import AdminAuditEvent
from app.models.enums import AdminRole, AttemptMode
from app.services import analytics_service, exam_engine
from app.services import question_service as qs
from tests.test_api_account import PASSWORD, _auth, _register
from tests.test_api_admin import _app_client, _token
from tests.test_exam_engine import _approved, _learner
from tests.test_question_bank import _mcq


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _app_client(seeded_session, admin_api_enabled=True, auth_rate_limit_per_minute=1000)


def _submit(session: Session, email: str, answer: object) -> None:
    user = _learner(session, email)
    data = exam_engine.AttemptRequest(mode=AttemptMode.DIAGNOSTIC, question_count=5)
    attempt = exam_engine.start_attempt(session, user, data)
    for item in attempt.items:
        exam_engine.answer(session, user, attempt.id, item.position, answer)
    exam_engine.submit(session, user, attempt.id)


def test_learner_accounts_need_the_admin_role(api: TestClient, seeded_session: Session) -> None:
    _register(api)
    for role in (AdminRole.VIEWER, AdminRole.REVIEWER, AdminRole.OPERATOR):
        headers = _token(seeded_session, role)
        assert api.get("/api/v1/admin/learners", headers=headers).status_code == 403
        assert api.get("/api/v1/admin/audit", headers=headers).status_code == 403
    assert api.get("/api/v1/admin/learners").status_code == 401


def test_admin_lists_and_searches_learners(api: TestClient, seeded_session: Session) -> None:
    _register(api)
    _register(api, "second@example.org", display_name="Nadia")
    _approved(seeded_session)
    _submit(seeded_session, "learner@example.org", ["B"])
    admin = _token(seeded_session, AdminRole.ADMIN)

    page = api.get("/api/v1/admin/learners", headers=admin).json()
    assert page["total"] == 2
    found = api.get("/api/v1/admin/learners?search=nad", headers=admin).json()["items"]
    assert [row["email"] for row in found] == ["second@example.org"]
    learner = api.get("/api/v1/admin/learners?search=learner@", headers=admin).json()["items"][0]
    assert learner["submitted_attempts"] == 1
    assert "password_hash" not in learner
    wildcard = api.get("/api/v1/admin/learners?search=%25", headers=admin).json()
    assert wildcard["total"] == 0  # "%" is matched literally, not as a wildcard


def test_disabling_a_learner_ends_access_at_once(api: TestClient, seeded_session: Session) -> None:
    tokens = _register(api)
    learner = _auth(tokens)
    user_id = tokens["user"]["id"]
    admin = _token(seeded_session, AdminRole.ADMIN, "ops-lead")
    url = f"/api/v1/admin/learners/{user_id}"

    assert api.post(f"{url}/disable", json={"reason": ""}, headers=admin).status_code == 422
    disabled = api.post(f"{url}/disable", json={"reason": "Abuse report #12"}, headers=admin)
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "disabled"
    again = api.post(f"{url}/disable", json={"reason": "Twice"}, headers=admin)
    assert again.status_code == 409

    assert api.get("/api/v1/me", headers=learner).status_code == 401
    refresh = api.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401
    login = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    )
    assert login.json()["error"]["code"] == "account_disabled"

    enabled = api.post(f"{url}/enable", json={"reason": "Appeal accepted"}, headers=admin)
    assert enabled.json()["status"] == "active"
    login = api.post(
        "/api/v1/auth/login", json={"email": "learner@example.org", "password": PASSWORD}
    )
    assert login.status_code == 200

    trail = api.get(f"/api/v1/admin/audit?target_id={user_id}", headers=admin).json()["items"]
    assert [(e["action"], e["actor"], e["detail"]["reason"]) for e in trail] == [
        ("learner.enable", "token:ops-lead", "Appeal accepted"),
        ("learner.disable", "token:ops-lead", "Abuse report #12"),
    ]
    assert trail[1]["detail"]["sessions_revoked"] == 1
    missing = "/api/v1/admin/learners/00000000-0000-0000-0000-000000000000/disable"
    assert api.post(missing, json={"reason": "None"}, headers=admin).status_code == 404


def test_audit_trail_is_append_only(seeded_session: Session) -> None:
    event = AdminAuditEvent(
        actor="token:x", action="learner.disable", target_type="learner", target_id="1"
    )
    seeded_session.add(event)
    seeded_session.flush()
    for statement in (
        "UPDATE admin_audit_events SET actor = 'someone else'",
        "DELETE FROM admin_audit_events",
    ):
        with pytest.raises(DBAPIError, match="append-only"), seeded_session.begin_nested():
            seeded_session.execute(text(statement))
    bad = AdminAuditEvent(actor="token:x", action="Bad Action", target_type="t", target_id="1")
    with pytest.raises(DBAPIError), seeded_session.begin_nested():
        seeded_session.add(bad)
        seeded_session.flush()


def test_content_decisions_are_audited(api: TestClient, seeded_session: Session) -> None:
    question = qs.create_question(seeded_session, _mcq(), author="alice")
    qs.submit_for_review(seeded_session, question.id)
    reviewer = _token(seeded_session, AdminRole.REVIEWER, "bob")
    base = f"/api/v1/admin/questions/{question.id}"
    approved = api.post(f"{base}/review", json={"approve": True, "notes": "ok"}, headers=reviewer)
    assert approved.status_code == 200, approved.text
    assert api.post(f"{base}/retire", headers=reviewer).status_code == 200
    actions = seeded_session.scalars(
        select(AdminAuditEvent.action)
        .where(AdminAuditEvent.target_id == str(question.id))
        .order_by(AdminAuditEvent.at, AdminAuditEvent.action)
    ).all()
    assert sorted(actions) == ["question.approve", "question.retire"]


def test_overview_counts_real_rows_only(api: TestClient, seeded_session: Session) -> None:
    viewer = _token(seeded_session, AdminRole.VIEWER)
    empty = api.get("/api/v1/admin/analytics/overview", headers=viewer).json()
    assert empty["learners_total"] == 0
    assert empty["accuracy_percent"] is None
    assert len(empty["daily"]) == 30
    assert all(d["attempts_submitted"] == 0 for d in empty["daily"])

    _register(api)
    _approved(seeded_session)
    _submit(seeded_session, "learner@example.org", ["A"])
    _submit(seeded_session, "learner@example.org", ["B"])
    data = api.get("/api/v1/admin/analytics/overview", headers=viewer).json()
    assert data["learners_total"] == 1
    assert data["learners_active_7_days"] == 1
    assert data["attempts_submitted"] == 2
    assert data["submitted_by_mode"] == {"diagnostic": 2}
    assert data["questions_by_status"] == {"approved": 1}
    assert Decimal(data["accuracy_percent"]) == 50
    today = data["daily"][-1]
    assert today["day"] == datetime.now(UTC).date().isoformat()
    assert (today["registrations"], today["attempts_submitted"], today["questions_answered"]) == (
        1,
        2,
        2,
    )
    assert "learner@example.org" not in str(data)


def test_overview_days_are_a_fixed_window(seeded_session: Session) -> None:
    now = datetime(2026, 12, 11, 12, tzinfo=UTC)
    days = analytics_service.overview(seeded_session, now=now).daily
    assert days[0].day == (now - timedelta(days=29)).date()
    assert days[-1].day == now.date()


def test_question_statistics_flag_hard_questions(api: TestClient, seeded_session: Session) -> None:
    _register(api)
    _approved(seeded_session)
    for answer in (["A"], ["A"], ["B"], None):
        _submit(seeded_session, "learner@example.org", answer)
    viewer = _token(seeded_session, AdminRole.VIEWER)
    reviewer = _token(seeded_session, AdminRole.REVIEWER)
    url = "/api/v1/admin/analytics/questions"
    assert api.get(url, headers=viewer).status_code == 403
    assert api.get(url, headers=reviewer).json() == []  # fewer than 10 responses
    stats = api.get(f"{url}?min_responses=4", headers=reviewer).json()
    assert len(stats) == 1
    assert Decimal(stats[0]["mean_score_percent"]) == 25
    assert Decimal(stats[0]["unanswered_percent"]) == 25
    assert stats[0]["responses"] == 4
