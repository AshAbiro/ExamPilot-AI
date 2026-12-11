"""Study plan: mistake review schedule, weak areas, streaks and recommendations."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.account import User
from app.models.content import Question
from app.models.enums import AttemptMode
from app.services import exam_engine
from app.services import question_service as qs
from app.services.study_plan_service import review_states, study_plan
from tests.conftest import _client_for
from tests.test_api_account import PASSWORD, _auth, _register
from tests.test_exam_engine import T0, _approved, _learner

RIGHT: list[str] = ["B"]
WRONG: list[str] = ["A"]


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _client_for(seeded_session, auth_rate_limit_per_minute=1000)


@pytest.fixture
def user(api: TestClient, seeded_session: Session) -> User:
    _register(api)
    return _learner(seeded_session)


def _take(
    session: Session,
    user: User,
    answers: dict[Question, Any],
    *,
    at: Any,
    **request: Any,
) -> None:
    """Start an attempt at ``at``, answer the given questions and submit it."""
    data = exam_engine.AttemptRequest(
        mode=AttemptMode.DIAGNOSTIC, question_count=request.pop("count", 50), **request
    )
    attempt = exam_engine.start_attempt(session, user, data, now=at)
    positions = {item.question_id: item.position for item in attempt.items}
    for question, response in answers.items():
        if question.id in positions:
            exam_engine.answer(session, user, attempt.id, positions[question.id], response, now=at)
    exam_engine.submit(session, user, attempt.id, now=at)


def test_a_new_learner_is_pointed_to_a_diagnostic(seeded_session: Session, user: User) -> None:
    plan = study_plan(seeded_session, user, now=T0)
    assert (plan.review_due, plan.review_scheduled, plan.streak_days) == (0, 0, 0)
    assert plan.weak_areas == []
    assert [r.kind for r in plan.recommendations] == ["diagnostic"]


def test_missed_questions_follow_the_review_schedule(seeded_session: Session, user: User) -> None:
    missed = _approved(seeded_session)
    known = _approved(seeded_session, prompt="Pick B again.")
    _take(seeded_session, user, {missed: WRONG, known: RIGHT}, at=T0)

    states = review_states(seeded_session, user)
    assert [(s.question_id, s.streak, s.due_at) for s in states] == [(missed.id, 0, T0)]
    plan = study_plan(seeded_session, user, now=T0)
    assert plan.review_due == 1
    assert [r.kind for r in plan.recommendations] == ["review"]

    # Each full-marks review pushes the next one out: 1 day, then 3 days, then mastered.
    day1 = T0 + timedelta(hours=1)
    _take(seeded_session, user, {missed: RIGHT}, at=day1, review_only=True)
    assert review_states(seeded_session, user)[0].due_at == day1 + timedelta(days=1)
    assert study_plan(seeded_session, user, now=day1).review_due == 0

    day2 = day1 + timedelta(days=1)
    _take(seeded_session, user, {missed: RIGHT}, at=day2, review_only=True)
    assert review_states(seeded_session, user)[0].due_at == day2 + timedelta(days=3)

    # A mistake resets the schedule.
    day5 = day2 + timedelta(days=3)
    _take(seeded_session, user, {missed: WRONG}, at=day5, review_only=True)
    assert [(s.streak, s.due_at) for s in review_states(seeded_session, user)] == [(0, day5)]

    for n in range(3):
        later = day5 + timedelta(days=10 * (n + 1))
        _take(seeded_session, user, {missed: RIGHT, known: RIGHT}, at=later)
    assert review_states(seeded_session, user) == []


def test_review_attempts_serve_only_due_questions(
    api: TestClient, seeded_session: Session, user: User
) -> None:
    missed = _approved(seeded_session)
    known = _approved(seeded_session, prompt="Another question.")
    headers = _auth(api.post("/api/v1/auth/login", json=_login()).json())
    body = {"mode": "practice", "question_count": 10, "review_only": True}

    refused = api.post("/api/v1/attempts", json=body, headers=headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "nothing_to_review"

    _take(seeded_session, user, {missed: WRONG, known: RIGHT}, at=T0)
    attempt = api.post("/api/v1/attempts", json=body, headers=headers)
    assert attempt.status_code == 201, attempt.text
    assert [i["question_id"] for i in attempt.json()["items"]] == [str(missed.id)]


def test_retired_questions_leave_the_review(seeded_session: Session, user: User) -> None:
    missed = _approved(seeded_session)
    _take(seeded_session, user, {missed: WRONG}, at=T0)
    qs.retire_question(seeded_session, missed.id)
    assert review_states(seeded_session, user) == []


def test_weak_areas_need_enough_evidence(
    api: TestClient, seeded_session: Session, user: User
) -> None:
    questions = [_approved(seeded_session, prompt=f"Question {n}") for n in range(5)]
    _take(seeded_session, user, dict.fromkeys(questions, WRONG), at=T0, count=4)
    assert study_plan(seeded_session, user, now=T0).weak_areas == []  # only 4 scored

    _take(seeded_session, user, dict.fromkeys(questions, RIGHT), at=T0, count=1)
    plan = study_plan(seeded_session, user, now=T0)
    assert [(a.kind, a.key, a.questions, a.accuracy_percent) for a in plan.weak_areas] == [
        ("question_type", "multiple_choice", 5, 20),
        ("subject", "english-language", 5, 20),
    ]
    kinds = [r.kind for r in plan.recommendations]
    assert kinds == ["review", "weak_question_type", "weak_subject"]

    headers = _auth(api.post("/api/v1/auth/login", json=_login()).json())
    payload = api.get("/api/v1/me/study-plan", headers=headers).json()
    assert payload["rules"]["weak_min_questions"] == 5
    assert payload["recommendations"][1]["key"] == "multiple_choice"
    filtered = api.post(
        "/api/v1/attempts",
        json={"mode": "practice", "question_type": "matching", "question_count": 5},
        headers=headers,
    )
    assert filtered.status_code == 409  # the filter is applied: no matching questions exist


def test_streak_counts_local_days_with_answers(seeded_session: Session, user: User) -> None:
    question = _approved(seeded_session)
    dhaka = 6 * 60
    # 20:00 UTC is 02:00 the next day in Dhaka.
    for at in (T0 - timedelta(days=2), T0 - timedelta(days=1), T0.replace(hour=20)):
        _take(seeded_session, user, {question: RIGHT}, at=at)
    _take(seeded_session, user, {}, at=T0 - timedelta(days=5))  # nothing answered: no day

    utc = study_plan(seeded_session, user, now=T0.replace(hour=21))
    assert (utc.answered_today, utc.streak_days) == (1, 3)
    local = study_plan(seeded_session, user, utc_offset_minutes=dhaka, now=T0.replace(hour=21))
    assert (local.answered_today, local.streak_days) == (1, 1)  # nothing on Dec 11, Dhaka time
    later = study_plan(seeded_session, user, now=T0 + timedelta(days=3))
    assert later.streak_days == 0


def test_study_plan_is_private_and_needs_sign_in(
    api: TestClient, seeded_session: Session, user: User
) -> None:
    missed = _approved(seeded_session)
    _take(seeded_session, user, {missed: WRONG}, at=T0)
    other = _auth(_register(api, "other@example.org"))
    plan = api.get("/api/v1/me/study-plan", headers=other).json()
    assert plan["review_scheduled"] == 0
    assert [r["kind"] for r in plan["recommendations"]] == ["diagnostic"]
    assert api.get("/api/v1/me/study-plan").status_code == 401
    bad = api.get("/api/v1/me/study-plan?utc_offset_minutes=9999", headers=other)
    assert bad.status_code == 422


def test_question_type_is_validated(api: TestClient, user: User) -> None:
    headers = _auth(api.post("/api/v1/auth/login", json=_login()).json())
    body = {"mode": "practice", "question_type": "essay"}
    assert api.post("/api/v1/attempts", json=body, headers=headers).status_code == 422


def _login() -> dict[str, str]:
    return {"email": "learner@example.org", "password": PASSWORD}
