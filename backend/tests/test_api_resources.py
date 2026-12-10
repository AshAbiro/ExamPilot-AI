"""Resource registry API: visibility rules, filtering and data exposure."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ReviewStatus
from app.models.resource import ResourceRecord


def test_lists_seeded_resources_with_safe_defaults(client: TestClient) -> None:
    body = client.get("/api/v1/resources").json()
    assert body["total"] == 4
    for item in body["items"]:
        assert item["verification_status"] == "discovered"
        assert item["license_status"] == "unknown"
        assert item["commercial_use_status"] == "unknown"
        assert item["redistribution_status"] == "unknown"
        assert item["ai_training_status"] == "unknown"
        assert item["acquisition_status"] == "not_acquired"


def test_filter_by_exam_and_category(client: TestClient) -> None:
    ielts = client.get("/api/v1/resources", params={"exam": "ielts-academic"}).json()
    assert ielts["total"] == 2
    samples = client.get("/api/v1/resources", params={"category": "sample_questions"}).json()
    assert [i["exam_slug"] for i in samples["items"]] == ["bracu-admission"]
    assert client.get("/api/v1/resources", params={"exam": "nope"}).json()["total"] == 0


def test_detail_never_exposes_internal_review_material(
    client: TestClient, seeded_session: Session
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    record.permission_evidence = "Email from rights holder, private"
    record.review_notes = "internal reviewer note"
    seeded_session.flush()
    response = client.get(f"/api/v1/resources/{record.id}")
    assert response.status_code == 200
    body = response.json()
    assert "permission_evidence" not in body
    assert "review_notes" not in body
    assert "private" not in response.text
    assert body["public_question_bank_eligible"] is False
    assert body["license"]["identifier"] in {"OFFICIAL-REFERENCE-ONLY", "UNKNOWN"}


@pytest.mark.parametrize(
    "hidden", [ReviewStatus.RESTRICTED, ReviewStatus.REJECTED, ReviewStatus.ARCHIVED]
)
def test_hidden_statuses_are_invisible(
    client: TestClient, seeded_session: Session, hidden: ReviewStatus
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    record.verification_status = hidden
    seeded_session.flush()
    assert client.get(f"/api/v1/resources/{record.id}").status_code == 404
    listing = client.get("/api/v1/resources").json()
    assert str(record.id) not in {i["id"] for i in listing["items"]}
    assert listing["total"] == 3
    filtered = client.get("/api/v1/resources", params={"verification_status": hidden.value}).json()
    assert filtered["total"] == 0


def test_unknown_resource_is_404(client: TestClient) -> None:
    response = client.get(f"/api/v1/resources/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_invalid_resource_id_is_422(client: TestClient) -> None:
    response = client.get("/api/v1/resources/123")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["loc"] == ["path", "resource_id"]


def test_resource_pagination_bounds(client: TestClient) -> None:
    body = client.get("/api/v1/resources", params={"page_size": 1, "page": 2}).json()
    assert len(body["items"]) == 1
    assert body["total_pages"] == 4
    assert client.get("/api/v1/resources", params={"page_size": 500}).status_code == 422
