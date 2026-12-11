"""AI-drafted questions: unavailable without a provider; validated, de-duplicated, reviewed."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.errors import AIErrorCode
from ai_engine.gateway import AIGateway
from ai_engine.providers.mock import DeterministicMockProvider
from ai_engine.registry import ProviderRegistry
from app.api.admin.generation import get_gateway
from app.models.audit import AdminAuditEvent
from app.models.content import Question
from app.models.enums import AdminRole, ContentStatus, PracticeContentOrigin, QuestionType
from app.services import generation_service as gs
from app.services import question_service as qs
from tests.test_api_admin import _app_client, _token
from tests.test_exam_engine import _approved

URL = "/api/v1/admin/generation/questions"


def _draft(prompt: str, correct: str = "B", **extra: Any) -> dict[str, Any]:
    return {
        "prompt": prompt,
        "options": [{"key": "A", "text": "tiny"}, {"key": "B", "text": "enormous"}],
        "answer_spec": {"correct": [correct]},
        "explanation": "'Enormous' means very large.",
        **extra,
    }


@pytest.fixture
def api(seeded_session: Session) -> Iterator[TestClient]:
    yield from _app_client(seeded_session, admin_api_enabled=True)


def _use_mock(api: TestClient, drafts: list[dict[str, Any]]) -> DeterministicMockProvider:
    provider = DeterministicMockProvider(structured_fixtures={"DraftBatch": {"questions": drafts}})
    registry = ProviderRegistry()
    registry.register(provider)
    api.app.dependency_overrides[get_gateway] = lambda: AIGateway(registry)  # type: ignore[attr-defined]
    return provider


def test_without_a_provider_generation_is_unavailable(
    api: TestClient, seeded_session: Session
) -> None:
    reviewer = _token(seeded_session, AdminRole.REVIEWER)
    response = api.post(URL, json={"question_type": "multiple_choice"}, headers=reviewer)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_unavailable"
    assert seeded_session.scalar(select(Question.id)) is None  # nothing invented


def test_drafts_are_validated_deduplicated_and_sent_to_review(
    api: TestClient, seeded_session: Session
) -> None:
    _approved(seeded_session)  # "Which word means 'very large'?"
    _use_mock(
        api,
        [
            _draft("Which word means 'extremely big'?"),
            _draft("Which word is wrong?", correct="Z"),  # key not among the options
            _draft("  which word means   'VERY large'? "),  # duplicate of the bank
        ],
    )
    alice = _token(seeded_session, AdminRole.REVIEWER, "alice")
    body = {"question_type": "multiple_choice", "count": 3, "exam_slug": "ielts-academic"}
    viewer = _token(seeded_session, AdminRole.VIEWER)
    assert api.post(URL, json=body, headers=viewer).status_code == 403

    response = api.post(URL, json=body, headers=alice)
    assert response.status_code == 201, response.text
    data = response.json()
    assert len(data["accepted_question_ids"]) == 1
    assert [r["index"] for r in data["rejected"]] == [1, 2]
    assert "duplicate" in data["rejected"][1]["reason"]
    assert data["prompt_version"] == gs.PROMPT_VERSION

    question = seeded_session.get(Question, data["accepted_question_ids"][0])
    assert question is not None
    assert question.origin is PracticeContentOrigin.AI_GENERATED
    assert question.status is ContentStatus.PENDING_REVIEW
    assert question.ai_model == "mock:" + data["model"]
    assert question.created_by == "token:alice"

    review_url = f"/api/v1/admin/questions/{question.id}/review"
    own = api.post(review_url, json={"approve": True}, headers=alice)
    assert own.status_code == 409  # the requester cannot approve their own batch
    bob = _token(seeded_session, AdminRole.REVIEWER, "bob")
    assert api.post(review_url, json={"approve": True}, headers=bob).status_code == 200

    event = seeded_session.scalars(
        select(AdminAuditEvent).where(AdminAuditEvent.action == "generation.questions")
    ).one()
    assert event.actor == "token:alice"
    assert event.detail["rejected"] == 2


def test_grounding_needs_an_approved_passage(api: TestClient, seeded_session: Session) -> None:
    passage = qs.create_passage(
        seeded_session,
        title="Rivers",
        body="The Padma is a major river.",
        origin=PracticeContentOrigin.ORIGINAL,
        author="alice",
    )
    _use_mock(api, [_draft("Which river is named in the passage?")])
    reviewer = _token(seeded_session, AdminRole.REVIEWER, "carol")
    body = {"question_type": "multiple_choice", "count": 1, "passage_id": str(passage.id)}
    pending = api.post(URL, json=body, headers=reviewer)
    assert pending.status_code == 422  # the passage is still pending review

    qs.review_passage(seeded_session, passage.id, reviewer="bob", approve=True, notes=None)
    grounded = api.post(URL, json=body, headers=reviewer)
    assert grounded.status_code == 201, grounded.text
    question = seeded_session.get(Question, grounded.json()["accepted_question_ids"][0])
    assert question is not None and question.passage_id == passage.id


def test_prompt_is_versioned_and_grounded() -> None:
    data = gs.GenerationRequest(question_type=QuestionType.NUMERIC, count=2, topic_hint="Ratios")
    system, prompt = gs.build_prompt(data, None)
    assert "official" in system and "JSON" in system
    assert "Write 2 numeric questions." in prompt
    assert '"value": 42' in prompt
    assert "Topic: Ratios" in prompt


def test_provider_failures_are_reported_not_hidden(
    api: TestClient, seeded_session: Session
) -> None:
    provider = DeterministicMockProvider(failures=[AIErrorCode.AUTHENTICATION])
    registry = ProviderRegistry()
    registry.register(provider)
    api.app.dependency_overrides[get_gateway] = lambda: AIGateway(registry)  # type: ignore[attr-defined]
    reviewer = _token(seeded_session, AdminRole.REVIEWER)
    response = api.post(URL, json={"question_type": "multiple_choice"}, headers=reviewer)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_failed"
    assert provider.calls == 1  # authentication errors are not retried
