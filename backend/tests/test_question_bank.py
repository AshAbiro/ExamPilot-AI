"""Question bank: authoring, four-eyes review, rights gate, versioning and the admin API."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, PolicyViolationError
from app.models.content import Question
from app.models.discovery import LicenseEvidence
from app.models.enums import (
    AdminRole,
    ContentStatus,
    PermissionKind,
    PermissionStatus,
    PracticeContentOrigin,
    QuestionType,
    StudyLanguage,
)
from app.models.resource import ResourceRecord
from app.services import question_service as qs
from app.services import rights_service
from tests.test_acquisition_and_processing_service import _grant_rights
from tests.test_api_admin import _app_client, _token

ORIGINAL = PracticeContentOrigin.ORIGINAL


def _mcq(**overrides: Any) -> qs.QuestionInput:
    data = qs.QuestionInput(
        question_type=QuestionType.MULTIPLE_CHOICE,
        prompt="Which word means 'very large'?",
        answer_spec={"correct": ["B"]},
        origin=ORIGINAL,
        options=[qs.OptionInput("A", "tiny"), qs.OptionInput("B", "enormous")],
        explanation="'Enormous' means very large; 'tiny' means very small.",
        exam_slug="ielts-academic",
        subject_slug="english-language",
    )
    for name, value in overrides.items():
        setattr(data, name, value)
    return data


def _pending(session: Session, **overrides: Any) -> Question:
    question = qs.create_question(session, _mcq(**overrides), author="alice")
    return qs.submit_for_review(session, question.id)


def test_question_is_created_as_draft_with_ordered_options(seeded_session: Session) -> None:
    question = qs.create_question(seeded_session, _mcq(), author="alice")
    assert question.status is ContentStatus.DRAFT
    assert question.version == 1
    assert question.exam_id is not None
    assert question.subject_id is not None
    assert [(o.key, o.position) for o in question.options] == [("A", 1), ("B", 2)]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"answer_spec": {"correct": ["Z"]}}, "Invalid answer key"),
        ({"prompt": "   "}, "prompt cannot be empty"),
        ({"exam_slug": "no-such-exam"}, "Unknown exam"),
        ({"topic_slug": "anything", "subject_slug": None}, "needs its subject"),
        ({"origin": PracticeContentOrigin.AI_GENERATED}, "model and prompt version"),
        ({"ai_model": "some-model"}, "Only AI-generated"),
        ({"origin": PracticeContentOrigin.LICENSED_RESOURCE}, "must name that resource"),
        (
            {"options": [qs.OptionInput("A", "x"), qs.OptionInput("A", "y")]},
            "Option keys must be unique",
        ),
    ],
)
def test_invalid_questions_are_rejected(
    seeded_session: Session, overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(InvalidInputError, match=message):
        qs.create_question(seeded_session, _mcq(**overrides), author="alice")


def test_author_cannot_approve_own_question(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    with pytest.raises(PolicyViolationError, match="own question"):
        qs.review_question(seeded_session, question.id, reviewer="alice", approve=True, notes=None)
    assert question.status is ContentStatus.PENDING_REVIEW


def test_independent_reviewer_approves(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes="Good")
    assert question.status is ContentStatus.APPROVED
    assert question.reviewed_by == "bob"
    assert question.reviewed_at is not None


def test_question_without_explanation_cannot_be_approved(seeded_session: Session) -> None:
    question = _pending(seeded_session, explanation=None)
    with pytest.raises(PolicyViolationError, match="explanation is required"):
        qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)


def test_rejection_needs_a_reason_and_allows_rework(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    with pytest.raises(InvalidInputError, match="why"):
        qs.review_question(seeded_session, question.id, reviewer="bob", approve=False, notes=" ")
    qs.review_question(
        seeded_session, question.id, reviewer="bob", approve=False, notes="Distractor too easy"
    )
    assert question.status is ContentStatus.REJECTED
    edited = qs.update_question(
        seeded_session, question.id, _mcq(prompt="Which word means 'huge'?"), editor="carol"
    )
    assert edited.status is ContentStatus.DRAFT
    assert edited.created_by == "carol"  # the last editor counts as the author
    assert edited.reviewed_by is None


def test_approved_question_cannot_be_edited_in_place(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)
    with pytest.raises(ConflictError, match="revise"):
        qs.update_question(seeded_session, question.id, _mcq(), editor="alice")


def test_database_refuses_self_approval_even_without_the_service(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    seeded_session.flush()
    statement = (
        update(Question)
        .where(Question.id == question.id)
        .values(status=ContentStatus.APPROVED, reviewed_by="alice", reviewed_at=datetime.now(UTC))
    )
    with (
        pytest.raises(IntegrityError, match="approved_requires_independent_review"),
        seeded_session.begin_nested(),
    ):
        seeded_session.execute(statement)


def _resource(session: Session) -> ResourceRecord:
    return session.scalars(select(ResourceRecord).order_by(ResourceRecord.id).limit(1)).one()


def test_resource_without_verified_redistribution_rights_blocks_approval(
    seeded_session: Session,
) -> None:
    resource = _resource(seeded_session)
    question = _pending(
        seeded_session,
        origin=PracticeContentOrigin.LICENSED_RESOURCE,
        source_resource_id=resource.id,
    )
    with pytest.raises(PolicyViolationError, match="not eligible for the question bank"):
        qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)

    _grant_rights(seeded_session, resource)  # approved and licensed, but no redistribution yet
    with pytest.raises(PolicyViolationError, match="not eligible"):
        qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)

    evidence = seeded_session.scalars(
        select(LicenseEvidence).where(LicenseEvidence.resource_id == resource.id)
    ).one()
    for kind in (PermissionKind.REDISTRIBUTION, PermissionKind.COMMERCIAL_USE):
        rights_service.set_permission(
            seeded_session,
            resource,
            permission=kind,
            new_status=PermissionStatus.ALLOWED,
            changed_by="carol",
            reason="cc-by",
            evidence_id=evidence.id,
        )
    qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)
    assert question.status is ContentStatus.APPROVED


def test_ai_generated_question_records_provenance_and_still_needs_review(
    seeded_session: Session,
) -> None:
    question = _pending(
        seeded_session,
        origin=PracticeContentOrigin.AI_GENERATED,
        ai_model="model-x",
        ai_prompt_version="v1",
    )
    assert question.origin is PracticeContentOrigin.AI_GENERATED
    with pytest.raises(PolicyViolationError):
        qs.review_question(seeded_session, question.id, reviewer="alice", approve=True, notes=None)
    qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)
    assert question.status is ContentStatus.APPROVED


def test_question_on_passage_needs_the_passage_approved(seeded_session: Session) -> None:
    passage = qs.create_passage(
        seeded_session,
        title="Urban trees",
        body="Cities are planting more trees to reduce summer heat.",
        origin=ORIGINAL,
        author="alice",
    )
    question = _pending(seeded_session, passage_id=passage.id)
    with pytest.raises(PolicyViolationError, match="passage must be approved"):
        qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)
    with pytest.raises(PolicyViolationError, match="own passage"):
        qs.review_passage(seeded_session, passage.id, reviewer="alice", approve=True, notes=None)
    qs.review_passage(seeded_session, passage.id, reviewer="bob", approve=True, notes=None)
    qs.review_question(seeded_session, question.id, reviewer="bob", approve=True, notes=None)
    assert question.status is ContentStatus.APPROVED


def test_revision_keeps_old_version_live_until_new_one_is_approved(
    seeded_session: Session,
) -> None:
    v1 = _pending(seeded_session)
    qs.review_question(seeded_session, v1.id, reviewer="bob", approve=True, notes=None)

    v2 = qs.revise_question(seeded_session, v1.id, author="carol")
    assert (v2.version, v2.supersedes_id, v2.status) == (2, v1.id, ContentStatus.DRAFT)
    assert [o.key for o in v2.options] == ["A", "B"]
    with pytest.raises(ConflictError, match="newer version"):
        qs.revise_question(seeded_session, v1.id, author="dave")

    qs.update_question(
        seeded_session, v2.id, _mcq(prompt="Pick the synonym of 'huge'."), editor="carol"
    )
    qs.submit_for_review(seeded_session, v2.id)
    assert v1.status is ContentStatus.APPROVED  # still served while v2 is reviewed
    qs.review_question(seeded_session, v2.id, reviewer="bob", approve=True, notes=None)
    assert v2.status is ContentStatus.APPROVED
    assert v1.status is ContentStatus.RETIRED


def test_only_approved_questions_can_be_revised_or_retired(seeded_session: Session) -> None:
    question = _pending(seeded_session)
    with pytest.raises(ConflictError):
        qs.revise_question(seeded_session, question.id, author="bob")
    with pytest.raises(ConflictError):
        qs.retire_question(seeded_session, question.id)


# ---------------------------------------------------------------- admin API
@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _app_client(seeded_session, admin_api_enabled=True)


QUESTION_BODY: dict[str, Any] = {
    "question_type": "true_false_not_given",
    "prompt": "The passage says trees lower city temperatures.",
    "answer_spec": {"correct": "true"},
    "origin": "original",
    "explanation": "The first sentence says trees reduce summer heat.",
    "exam_slug": "ielts-academic",
}


def test_admin_api_author_and_reviewer_flow(api: TestClient, seeded_session: Session) -> None:
    author = _token(seeded_session, AdminRole.REVIEWER, "author")
    reviewer = _token(seeded_session, AdminRole.REVIEWER, "checker")

    created = api.post("/api/v1/admin/questions", json=QUESTION_BODY, headers=author)
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["status"], body["origin"], body["created_by"]) == (
        "draft",
        "original",
        "token:author",
    )
    qid = body["id"]

    assert api.post(f"/api/v1/admin/questions/{qid}/submit", headers=author).status_code == 200
    own = api.post(f"/api/v1/admin/questions/{qid}/review", json={"approve": True}, headers=author)
    assert own.status_code == 409
    assert own.json()["error"]["code"] == "policy_violation"

    approved = api.post(
        f"/api/v1/admin/questions/{qid}/review", json={"approve": True}, headers=reviewer
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    listed = api.get("/api/v1/admin/questions?status=approved", headers=reviewer).json()
    assert [q["id"] for q in listed["items"]] == [qid]
    assert api.get(f"/api/v1/admin/questions/{qid}", headers=reviewer).status_code == 200


def test_admin_api_validates_answer_keys_and_roles(
    api: TestClient, seeded_session: Session
) -> None:
    viewer = _token(seeded_session, AdminRole.VIEWER)
    reviewer = _token(seeded_session, AdminRole.REVIEWER)
    assert (
        api.post("/api/v1/admin/questions", json=QUESTION_BODY, headers=viewer).status_code == 403
    )
    bad = {**QUESTION_BODY, "answer_spec": {"correct": "maybe"}}
    response = api.post("/api/v1/admin/questions", json=bad, headers=reviewer)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"
    missing = api.get(
        "/api/v1/admin/questions/00000000-0000-0000-0000-000000000000", headers=viewer
    )
    assert missing.status_code == 404


def test_admin_api_passages(api: TestClient, seeded_session: Session) -> None:
    author = _token(seeded_session, AdminRole.REVIEWER, "writer")
    reviewer = _token(seeded_session, AdminRole.REVIEWER, "editor")
    created = api.post(
        "/api/v1/admin/passages",
        json={"title": "Urban trees", "body": "Trees cool cities.", "origin": "original"},
        headers=author,
    )
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    assert created.json()["status"] == "pending_review"
    rejected = api.post(
        f"/api/v1/admin/passages/{pid}/review",
        json={"approve": False, "notes": "Too short for a reading passage."},
        headers=reviewer,
    )
    assert rejected.json()["status"] == "rejected"
    listed = api.get("/api/v1/admin/passages?status=rejected", headers=reviewer).json()
    assert listed["total"] == 1


def test_staff_search_ranks_matches_and_accepts_bangla(
    api: TestClient, seeded_session: Session
) -> None:
    _pending(seeded_session, explanation="'Enormous' means very large.")
    _pending(
        seeded_session,
        prompt="Which word means 'very small'?",
        explanation="'Tiny' means very small; small things are not large.",
    )
    _pending(
        seeded_session,
        prompt="কোন শব্দের অর্থ 'খুব বড়'?",
        explanation="'বিশাল' মানে খুব বড়।",
        language=StudyLanguage.BN,
    )
    viewer = _token(seeded_session, AdminRole.VIEWER)

    def prompts(query: str) -> list[str]:
        response = api.get("/api/v1/admin/questions", params={"q": query}, headers=viewer)
        assert response.status_code == 200, response.text
        return [item["prompt"] for item in response.json()["items"]]

    # The prompt that says "large" ranks above the one whose explanation does.
    assert prompts("large") == ["Which word means 'very large'?", "Which word means 'very small'?"]
    assert prompts('"very small"') == ["Which word means 'very small'?"]
    assert prompts("large -small") == ["Which word means 'very large'?"]
    assert prompts("খুব") == ["কোন শব্দের অর্থ 'খুব বড়'?"]
    assert prompts("nonexistentword") == []
    assert prompts("'); drop table questions; --") == []  # treated as text, not SQL
    too_long = api.get("/api/v1/admin/questions", params={"q": "x" * 201}, headers=viewer)
    assert too_long.status_code == 422
    assert len(prompts("which")) == 2  # unchanged bank, nothing dropped


def test_staff_search_covers_passage_titles_and_bodies(
    api: TestClient, seeded_session: Session
) -> None:
    author = _token(seeded_session, AdminRole.REVIEWER, "writer")
    for title, body in (("Urban trees", "Trees cool cities."), ("Rivers", "Deltas form slowly.")):
        created = api.post(
            "/api/v1/admin/passages",
            json={"title": title, "body": body, "origin": "original"},
            headers=author,
        )
        assert created.status_code == 201, created.text
    found = api.get("/api/v1/admin/passages", params={"q": "cities"}, headers=author).json()
    assert [p["title"] for p in found["items"]] == ["Urban trees"]
    by_title = api.get("/api/v1/admin/passages", params={"q": "rivers"}, headers=author).json()
    assert [p["title"] for p in by_title["items"]] == ["Rivers"]
