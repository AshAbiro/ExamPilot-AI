"""Writing practice: reviewed tasks, private drafts, immutable submissions, human feedback."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import InvalidInputError, PolicyViolationError
from app.models.enums import AdminRole, ContentStatus, PracticeContentOrigin
from app.models.writing import WritingSubmission, WritingTask
from app.services import writing_service as ws
from tests.test_api_account import PASSWORD, _auth, _register
from tests.test_api_admin import _app_client, _token

ORIGINAL = PracticeContentOrigin.ORIGINAL


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _app_client(seeded_session, admin_api_enabled=True, auth_rate_limit_per_minute=1000)


def _task(session: Session, *, approve: bool = True, **overrides: Any) -> WritingTask:
    fields: dict[str, Any] = {
        "title": "Public transport",
        "prompt": "Some people think cities should make public transport free. Discuss.",
        "origin": ORIGINAL,
        "exam_slug": "ielts-academic",
        "min_words": 250,
        "suggested_minutes": 40,
    }
    data = ws.TaskInput(**(fields | overrides))
    task = ws.create_task(session, data, author="alice")
    if approve:
        ws.review_task(session, task.id, reviewer="bob", approve=True, notes=None)
    return task


def test_count_words_handles_spacing_and_bangla() -> None:
    assert ws.count_words("") == 0
    assert ws.count_words("  One  two\nthree\t") == 3
    assert ws.count_words("আমি বাংলায় লিখি") == 3


def test_tasks_need_independent_review_and_rights(seeded_session: Session) -> None:
    task = _task(seeded_session, approve=False)
    assert task.status is ContentStatus.PENDING_REVIEW
    with pytest.raises(PolicyViolationError):
        ws.review_task(seeded_session, task.id, reviewer="alice", approve=True, notes=None)
    with pytest.raises(InvalidInputError):
        ws.review_task(seeded_session, task.id, reviewer="bob", approve=False, notes=" ")
    with pytest.raises(InvalidInputError):
        _task(seeded_session, origin=PracticeContentOrigin.AI_GENERATED)  # no model recorded
    with pytest.raises(InvalidInputError):
        _task(seeded_session, exam_slug="no-such-exam")
    task.status = ContentStatus.APPROVED  # bypassing the service: the database refuses
    with pytest.raises(IntegrityError), seeded_session.begin_nested():
        seeded_session.flush()


def test_learners_see_only_approved_tasks(api: TestClient, seeded_session: Session) -> None:
    approved = _task(seeded_session)
    pending = _task(seeded_session, approve=False, title="Pending")
    learner = _auth(_register(api))
    tasks = api.get("/api/v1/writing/tasks", headers=learner).json()
    assert [t["id"] for t in tasks["items"]] == [str(approved.id)]
    assert "created_by" not in tasks["items"][0]
    refused = api.post(
        "/api/v1/writing/submissions", json={"task_id": str(pending.id)}, headers=learner
    )
    assert refused.status_code == 404
    assert api.get("/api/v1/writing/tasks").status_code == 401


def test_draft_save_submit_and_immutability(api: TestClient, seeded_session: Session) -> None:
    task = _task(seeded_session)
    learner = _auth(_register(api))
    started = api.post(
        "/api/v1/writing/submissions", json={"task_id": str(task.id)}, headers=learner
    )
    assert started.status_code == 201, started.text
    url = f"/api/v1/writing/submissions/{started.json()['id']}"

    empty = api.post(f"{url}/submit", headers=learner)
    assert empty.status_code == 422  # nothing written yet

    saved = api.put(url, json={"body": "Free transport helps people."}, headers=learner).json()
    assert (saved["status"], saved["word_count"]) == ("draft", 4)
    assert saved["feedback"] is None

    submitted = api.post(f"{url}/submit", headers=learner).json()
    assert submitted["status"] == "submitted"
    assert (
        api.post(f"{url}/submit", headers=learner).json()["submitted_at"]
        == (submitted["submitted_at"])
    )  # idempotent
    changed = api.put(url, json={"body": "Rewritten."}, headers=learner)
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "writing_submitted"
    assert api.delete(url, headers=learner).status_code == 409
    assert api.get(url, headers=learner).json()["body"] == "Free transport helps people."

    too_long = api.put(url, json={"body": "x" * 20_001}, headers=learner)
    assert too_long.status_code == 422


def test_drafts_can_be_deleted(api: TestClient, seeded_session: Session) -> None:
    task = _task(seeded_session)
    learner = _auth(_register(api))
    draft = api.post(
        "/api/v1/writing/submissions", json={"task_id": str(task.id)}, headers=learner
    ).json()
    url = f"/api/v1/writing/submissions/{draft['id']}"
    assert api.delete(url, headers=learner).status_code == 204
    assert api.get(url, headers=learner).status_code == 404


def test_responses_are_private(api: TestClient, seeded_session: Session) -> None:
    task = _task(seeded_session)
    owner = _auth(_register(api))
    other = _auth(_register(api, "other@example.org"))
    draft = api.post(
        "/api/v1/writing/submissions", json={"task_id": str(task.id)}, headers=owner
    ).json()
    url = f"/api/v1/writing/submissions/{draft['id']}"
    assert api.get(url, headers=other).status_code == 404
    assert api.put(url, json={"body": "mine now"}, headers=other).status_code == 404
    assert api.delete(url, headers=other).status_code == 404
    assert api.get("/api/v1/writing/submissions", headers=other).json()["total"] == 0


def test_reviewer_feedback_is_anonymous_single_and_audited(
    api: TestClient, seeded_session: Session
) -> None:
    task = _task(seeded_session)
    learner = _auth(_register(api))
    draft = api.post(
        "/api/v1/writing/submissions", json={"task_id": str(task.id)}, headers=learner
    ).json()
    url = f"/api/v1/writing/submissions/{draft['id']}"
    api.put(url, json={"body": "A short essay about buses."}, headers=learner)

    reviewer = _token(seeded_session, AdminRole.REVIEWER, "carol")
    viewer = _token(seeded_session, AdminRole.VIEWER)
    queue_url = "/api/v1/admin/writing/submissions"
    assert api.get(queue_url, headers=viewer).status_code == 403
    assert api.get(queue_url, headers=reviewer).json()["total"] == 0  # drafts are private
    feedback_url = f"{queue_url}/{draft['id']}/feedback"
    early = api.post(feedback_url, json={"overall": "Good"}, headers=reviewer)
    assert early.status_code == 404

    api.post(f"{url}/submit", headers=learner)
    queue = api.get(queue_url, headers=reviewer).json()
    assert queue["total"] == 1
    assert "learner@example.org" not in str(queue) and "user_id" not in str(queue)

    bad = api.post(
        feedback_url, json={"overall": "Ok", "comments": {"style": "x"}}, headers=reviewer
    )
    assert bad.status_code == 422
    half = api.post(feedback_url, json={"overall": "Ok", "estimated_band": "6.3"}, headers=reviewer)
    assert half.status_code == 422
    given = api.post(
        feedback_url,
        json={
            "overall": "Clear position; develop each paragraph further.",
            "comments": {"organisation": "Use one idea per paragraph.", "grammar": " "},
            "estimated_band": "6.5",
        },
        headers=reviewer,
    )
    assert given.status_code == 201, given.text
    assert api.post(feedback_url, json={"overall": "Again"}, headers=reviewer).status_code == 409
    assert api.get(queue_url, headers=reviewer).json()["total"] == 0

    mine = api.get(url, headers=learner).json()
    assert mine["feedback"]["comments"] == {"organisation": "Use one idea per paragraph."}
    assert Decimal(mine["feedback"]["estimated_band"]) == Decimal("6.5")
    assert "not an official exam score" in mine["feedback_notice"]
    assert "reviewer" not in mine["feedback"]

    admin = _token(seeded_session, AdminRole.ADMIN)
    trail = api.get(f"/api/v1/admin/audit?target_id={draft['id']}", headers=admin).json()
    assert [(e["action"], e["actor"]) for e in trail["items"]] == [
        ("writing.feedback", "token:carol")
    ]

    export = api.get("/api/v1/me/export", headers=learner).json()
    assert export["writing"][0]["feedback"]["overall"].startswith("Clear position")


def test_admin_task_workflow_over_the_api(api: TestClient, seeded_session: Session) -> None:
    author = _token(seeded_session, AdminRole.REVIEWER, "alice")
    checker = _token(seeded_session, AdminRole.REVIEWER, "bob")
    body = {"title": "Letter", "prompt": "Write to a neighbour.", "origin": "original"}
    created = api.post("/api/v1/admin/writing/tasks", json=body, headers=author).json()
    review_url = f"/api/v1/admin/writing/tasks/{created['id']}/review"
    own = api.post(review_url, json={"approve": True}, headers=author)
    assert own.status_code == 409  # policy violation: authors cannot approve their own task
    approved = api.post(review_url, json={"approve": True}, headers=checker).json()
    assert approved["status"] == "approved"
    retired = api.post(
        f"/api/v1/admin/writing/tasks/{created['id']}/retire", headers=checker
    ).json()
    assert retired["status"] == "retired"
    listing = api.get("/api/v1/admin/writing/tasks?status=retired", headers=checker).json()
    assert listing["total"] == 1


def test_deleting_the_account_removes_responses(api: TestClient, seeded_session: Session) -> None:
    task = _task(seeded_session)
    learner = _auth(_register(api))
    api.post("/api/v1/writing/submissions", json={"task_id": str(task.id)}, headers=learner)
    deleted = api.request(
        "DELETE", "/api/v1/me", json={"password": PASSWORD, "confirm": True}, headers=learner
    )
    assert deleted.status_code == 204
    assert ws.list_tasks(seeded_session, offset=0, limit=5)[1] == 1  # the task stays
    assert seeded_session.scalar(select(func.count()).select_from(WritingSubmission)) == 0
