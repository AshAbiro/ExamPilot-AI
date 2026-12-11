"""Exam engine: approved questions only, hidden answer keys, server deadlines and scoring."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError
from app.models.account import User
from app.models.attempt import Attempt
from app.models.content import Question
from app.models.enums import AttemptMode, AttemptStatus, ContentStatus, QuestionType
from app.services import exam_engine
from app.services import question_service as qs
from tests.conftest import _client_for
from tests.test_api_account import PASSWORD, _auth, _register
from tests.test_question_bank import _mcq

T0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


def _approved(session: Session, **overrides: Any) -> Question:
    question = qs.create_question(session, _mcq(**overrides), author="alice")
    qs.submit_for_review(session, question.id)
    return qs.review_question(session, question.id, reviewer="bob", approve=True, notes=None)


def _bank(session: Session) -> list[Question]:
    """Two approved questions: a 1-point choice question and a 4-point matching one."""
    choice = _approved(session)
    matching = _approved(
        session,
        question_type=QuestionType.MATCHING,
        prompt="Match each word to its meaning.",
        answer_spec={"pairs": {"1": "A", "2": "B"}},
        options=[qs.OptionInput("A", "small"), qs.OptionInput("B", "large")],
        points=4,
    )
    return [choice, matching]


def _learner(session: Session, email: str = "learner@example.org") -> User:
    return session.scalars(select(User).where(User.email == email)).one()


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _client_for(seeded_session, auth_rate_limit_per_minute=1000)


@pytest.fixture
def learner(api: TestClient) -> dict[str, str]:
    return _auth(_register(api))


def _start(api: TestClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    response = api.post("/api/v1/attempts", json={"question_count": 10, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _position_of(attempt: dict[str, Any], question_type: str) -> int:
    return next(i["position"] for i in attempt["items"] if i["question_type"] == question_type)


def test_attempts_need_a_signed_in_learner(api: TestClient) -> None:
    assert api.post("/api/v1/attempts", json={"mode": "practice"}).status_code == 401
    assert api.get("/api/v1/attempts").status_code == 401


def test_empty_bank_is_reported_honestly(api: TestClient, learner: dict[str, str]) -> None:
    response = api.post("/api/v1/attempts", json={"mode": "practice"}, headers=learner)
    assert response.status_code == 409
    assert "No approved questions" in response.json()["error"]["message"]


def test_only_approved_questions_are_served(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    approved = _approved(seeded_session)
    qs.create_question(seeded_session, _mcq(prompt="A draft"), author="alice")
    pending = qs.create_question(seeded_session, _mcq(prompt="Pending"), author="alice")
    qs.submit_for_review(seeded_session, pending.id)
    retired = _approved(seeded_session, prompt="Old")
    qs.retire_question(seeded_session, retired.id)

    attempt = _start(api, learner, mode="practice")
    assert [i["question_id"] for i in attempt["items"]] == [str(approved.id)]
    assert attempt["question_count"] == 1  # fewer available than requested: honest count


def test_answer_keys_are_hidden_until_revealed(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="timed", duration_minutes=30)
    text = json.dumps(attempt)
    assert "answer_key" not in text
    assert "explanation" not in text
    assert all(i["feedback"] is None for i in attempt["items"])
    assert '"pairs"' not in text
    matching = next(i for i in attempt["items"] if i["question_type"] == "matching")
    assert matching["match_items"] == ["1", "2"]  # labels to match, not their answers
    assert '"correct": [' not in text
    assert attempt["score_notice"].startswith("Practice score")

    position = _position_of(attempt, "multiple_choice")
    saved = api.put(
        f"/api/v1/attempts/{attempt['id']}/items/{position}",
        json={"response": ["B"]},
        headers=learner,
    )
    assert saved.status_code == 200
    assert saved.json()["feedback"] is None  # no feedback during a timed attempt


def test_practice_mode_checks_and_locks_each_answer(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="practice")
    position = _position_of(attempt, "multiple_choice")
    url = f"/api/v1/attempts/{attempt['id']}/items/{position}"

    first = api.put(url, json={"response": ["A"]}, headers=learner).json()
    assert first["locked"] is True
    assert first["feedback"]["correct"] is False
    assert first["feedback"]["answer_key"] == {"correct": ["B"]}
    assert first["feedback"]["explanation"]

    retry = api.put(url, json={"response": ["B"]}, headers=learner)
    assert retry.status_code == 409
    assert retry.json()["error"]["code"] == "answer_locked"

    other = _position_of(attempt, "matching")
    view = api.get(f"/api/v1/attempts/{attempt['id']}", headers=learner).json()
    unanswered = next(i for i in view["items"] if i["position"] == other)
    assert unanswered["feedback"] is None  # unanswered items stay hidden


def test_submission_scores_on_the_server_and_is_idempotent(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="diagnostic")
    base = f"/api/v1/attempts/{attempt['id']}"
    choice = _position_of(attempt, "multiple_choice")
    matching = _position_of(attempt, "matching")
    api.put(f"{base}/items/{choice}", json={"response": ["B"]}, headers=learner)
    api.put(f"{base}/items/{matching}", json={"response": {"1": "A", "2": "A"}}, headers=learner)

    result = api.post(f"{base}/submit", headers=learner).json()
    assert result["status"] == "submitted"
    assert result["auto_submitted"] is False
    assert result["max_points"] == 5
    assert Decimal(result["score_points"]) == Decimal("3.00")  # 1 + half of 4
    assert result["correct_count"] == 1
    matched = next(i for i in result["items"] if i["position"] == matching)
    assert Decimal(matched["feedback"]["points_awarded"]) == Decimal("2.00")

    again = api.post(f"{base}/submit", headers=learner).json()
    assert (again["score_points"], again["submitted_at"]) == (
        result["score_points"],
        result["submitted_at"],
    )
    late = api.put(f"{base}/items/{choice}", json={"response": ["A"]}, headers=learner)
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "attempt_submitted"


def test_unanswered_and_malformed_answers_score_zero(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="diagnostic")
    base = f"/api/v1/attempts/{attempt['id']}"
    choice = _position_of(attempt, "multiple_choice")
    api.put(f"{base}/items/{choice}", json={"response": {"not": "a list"}}, headers=learner)
    result = api.post(f"{base}/submit", headers=learner).json()
    assert Decimal(result["score_points"]) == 0
    assert result["correct_count"] == 0


def test_deadline_is_enforced_by_the_server(seeded_session: Session, api: TestClient) -> None:
    _register(api)
    _bank(seeded_session)
    user = _learner(seeded_session)
    request = exam_engine.AttemptRequest(
        mode=AttemptMode.TIMED, question_count=5, duration_minutes=20
    )
    attempt = exam_engine.start_attempt(seeded_session, user, request, now=T0)
    assert attempt.deadline_at == T0 + timedelta(minutes=20)
    choice = next(i for i in attempt.items if i.points == 1).position
    exam_engine.answer(
        seeded_session, user, attempt.id, choice, ["B"], now=T0 + timedelta(minutes=5)
    )

    with pytest.raises(ConflictError) as error:
        exam_engine.answer(
            seeded_session, user, attempt.id, choice, ["A"], now=T0 + timedelta(minutes=21)
        )
    assert error.value.code == "attempt_expired"
    assert attempt.status is AttemptStatus.SUBMITTED
    assert attempt.auto_submitted is True
    assert attempt.submitted_at == attempt.deadline_at  # submitted as of the deadline
    assert attempt.score_points == Decimal("1.00")  # the in-time answer still counts


def test_overdue_attempt_is_submitted_when_next_viewed(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="mock", duration_minutes=60)
    seeded_session.execute(
        update(Attempt)
        .where(Attempt.id == attempt["id"])
        .values(
            started_at=datetime.now(UTC) - timedelta(hours=2),
            deadline_at=datetime.now(UTC) - timedelta(hours=1),
        )
    )
    seeded_session.expire_all()
    listed = api.get("/api/v1/attempts", headers=learner).json()
    assert listed["items"][0]["status"] == "submitted"
    assert listed["items"][0]["auto_submitted"] is True


def test_learners_cannot_see_each_others_attempts(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="practice")
    intruder = _auth(_register(api, "other@example.org"))
    base = f"/api/v1/attempts/{attempt['id']}"
    assert api.get(base, headers=intruder).status_code == 404
    assert api.put(f"{base}/items/1", json={"response": ["B"]}, headers=intruder).status_code == 404
    assert api.post(f"{base}/submit", headers=intruder).status_code == 404
    assert api.get("/api/v1/attempts", headers=intruder).json()["total"] == 0


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"mode": "timed"}, 422),  # timed needs a duration
        ({"mode": "practice", "duration_minutes": 10}, 422),  # untimed modes have none
        ({"mode": "mock", "duration_minutes": 0}, 422),
        ({"mode": "practice", "question_count": 0}, 422),
        ({"mode": "practice", "exam_slug": "no-such-exam"}, 422),
    ],
)
def test_attempt_requests_are_validated(
    api: TestClient,
    learner: dict[str, str],
    seeded_session: Session,
    body: dict[str, Any],
    status: int,
) -> None:
    _bank(seeded_session)
    assert api.post("/api/v1/attempts", json=body, headers=learner).status_code == status


def test_oversized_answers_are_refused(seeded_session: Session, api: TestClient) -> None:
    _register(api)
    _bank(seeded_session)
    user = _learner(seeded_session)
    request = exam_engine.AttemptRequest(mode=AttemptMode.DIAGNOSTIC, question_count=2)
    attempt = exam_engine.start_attempt(seeded_session, user, request)
    with pytest.raises(InvalidInputError, match="too long"):
        exam_engine.answer(seeded_session, user, attempt.id, 1, "x" * 5000)


def test_export_includes_attempts_and_deletion_removes_them(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="practice")
    exported = api.get("/api/v1/me/export", headers=learner).json()
    assert [a["id"] for a in exported["attempts"]] == [attempt["id"]]

    deleted = api.request(
        "DELETE", "/api/v1/me", json={"password": PASSWORD, "confirm": True}, headers=learner
    )
    assert deleted.status_code == 204, deleted.text
    remaining = seeded_session.scalar(select(func.count()).select_from(Attempt))
    assert remaining == 0


def test_database_requires_a_deadline_for_timed_attempts(
    seeded_session: Session, api: TestClient
) -> None:
    _register(api)
    _bank(seeded_session)
    user = _learner(seeded_session)
    request = exam_engine.AttemptRequest(mode=AttemptMode.PRACTICE, question_count=1)
    attempt = exam_engine.start_attempt(seeded_session, user, request)
    statement = update(Attempt).where(Attempt.id == attempt.id).values(mode=AttemptMode.TIMED)
    with (
        pytest.raises(IntegrityError, match="deadline_matches_mode"),
        seeded_session.begin_nested(),
    ):
        seeded_session.execute(statement)


def test_approved_questions_stay_fixed_in_started_attempts(
    seeded_session: Session, api: TestClient
) -> None:
    _register(api)
    original = _approved(seeded_session)
    user = _learner(seeded_session)
    request = exam_engine.AttemptRequest(mode=AttemptMode.DIAGNOSTIC, question_count=1)
    attempt = exam_engine.start_attempt(seeded_session, user, request)

    revised = qs.revise_question(seeded_session, original.id, author="carol")
    qs.update_question(seeded_session, revised.id, _mcq(prompt="New wording"), editor="carol")
    qs.submit_for_review(seeded_session, revised.id)
    qs.review_question(seeded_session, revised.id, reviewer="bob", approve=True, notes=None)
    assert original.status is ContentStatus.RETIRED

    assert attempt.items[0].question_id == original.id  # still the version that was shown
    assert attempt.items[0].question.prompt == original.prompt


# ----------------------------------------------------------------- progress
def test_progress_is_empty_before_any_submission(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    _start(api, learner, mode="practice")  # started, not submitted
    progress = api.get("/api/v1/me/progress", headers=learner).json()
    assert progress == {
        "submitted_attempts": 0,
        "unfinished_attempts": 1,
        "answered_questions": 0,
        "accuracy_percent": None,
        "by_question_type": [],
        "by_subject": [],
        "recent": [],
    }


def test_progress_reflects_only_submitted_results(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="diagnostic")
    base = f"/api/v1/attempts/{attempt['id']}"
    choice = _position_of(attempt, "multiple_choice")
    matching = _position_of(attempt, "matching")
    api.put(f"{base}/items/{choice}", json={"response": ["B"]}, headers=learner)
    api.put(f"{base}/items/{matching}", json={"response": {"1": "A", "2": "A"}}, headers=learner)
    api.post(f"{base}/submit", headers=learner)
    _start(api, learner, mode="practice")  # unfinished: counted, not scored

    progress = api.get("/api/v1/me/progress", headers=learner).json()
    assert progress["submitted_attempts"] == 1
    assert progress["unfinished_attempts"] == 1
    assert progress["answered_questions"] == 2
    assert Decimal(progress["accuracy_percent"]) == Decimal("60.0")  # 3 of 5 points
    by_type = {row["key"]: row for row in progress["by_question_type"]}
    assert Decimal(by_type["multiple_choice"]["accuracy_percent"]) == 100
    assert Decimal(by_type["matching"]["accuracy_percent"]) == 50
    assert [row["key"] for row in progress["by_subject"]] == ["english-language"]
    assert Decimal(progress["recent"][0]["score_percent"]) == Decimal("60.0")


def test_progress_is_private(
    api: TestClient, learner: dict[str, str], seeded_session: Session
) -> None:
    _bank(seeded_session)
    attempt = _start(api, learner, mode="diagnostic")
    api.post(f"/api/v1/attempts/{attempt['id']}/submit", headers=learner)
    other = _auth(_register(api, "other@example.org"))
    assert api.get("/api/v1/me/progress", headers=other).json()["submitted_attempts"] == 0
    assert api.get("/api/v1/me/progress").status_code == 401
