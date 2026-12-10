"""Resource registry API: visibility rules, filtering and data exposure.

Phase 1.2 tightened public visibility (documented in docs/RIGHTS_MANAGEMENT.md):
a resource is public only when it is ``approved`` (which the database allows
only with verified rights) **and** its ``public_display`` permission is
``allowed`` or ``conditional``. In Phase 1.1 discovered and pending records were
listed too; they are now hidden from the public API.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import LicenseStatus, PermissionStatus, ReviewStatus
from app.models.resource import ResourceRecord


def _publish(
    session: Session,
    record: ResourceRecord,
    display: PermissionStatus = PermissionStatus.ALLOWED,
) -> None:
    """Put a record into the only state the public API may show (test fixture data)."""
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "test fixture: rights verified"
    record.verification_status = ReviewStatus.APPROVED
    record.public_display_status = display
    session.flush()


@pytest.fixture
def published(seeded_session: Session) -> list[ResourceRecord]:
    records = list(seeded_session.scalars(select(ResourceRecord).order_by(ResourceRecord.title)))
    assert len(records) == 4
    for record in records:
        _publish(seeded_session, record)
    return records


def test_unreviewed_seed_resources_are_not_public(client: TestClient) -> None:
    body = client.get("/api/v1/resources").json()
    assert body["total"] == 0
    assert body["items"] == []


@pytest.mark.parametrize("status", [ReviewStatus.DISCOVERED, ReviewStatus.PENDING_REVIEW])
def test_unapproved_resource_detail_is_404(
    client: TestClient, seeded_session: Session, status: ReviewStatus
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    record.verification_status = status
    seeded_session.flush()
    assert client.get(f"/api/v1/resources/{record.id}").status_code == 404


@pytest.mark.parametrize(
    "display",
    [PermissionStatus.UNKNOWN, PermissionStatus.NOT_ALLOWED, PermissionStatus.EXPIRED],
)
def test_approved_without_display_permission_is_hidden(
    client: TestClient, seeded_session: Session, display: PermissionStatus
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    _publish(seeded_session, record, display)
    assert client.get(f"/api/v1/resources/{record.id}").status_code == 404
    assert client.get("/api/v1/resources").json()["total"] == 0


@pytest.mark.parametrize("display", [PermissionStatus.ALLOWED, PermissionStatus.CONDITIONAL])
def test_approved_and_displayable_is_public(
    client: TestClient, seeded_session: Session, display: PermissionStatus
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    _publish(seeded_session, record, display)
    assert client.get(f"/api/v1/resources/{record.id}").status_code == 200
    body = client.get("/api/v1/resources").json()
    assert [i["id"] for i in body["items"]] == [str(record.id)]


@pytest.mark.usefixtures("published")
def test_listing_keeps_safe_defaults(client: TestClient) -> None:
    body = client.get("/api/v1/resources").json()
    assert body["total"] == 4
    for item in body["items"]:
        assert item["verification_status"] == "approved"
        assert item["commercial_use_status"] == "unknown"
        assert item["redistribution_status"] == "unknown"
        assert item["ai_training_status"] == "unknown"
        assert item["acquisition_status"] == "not_acquired"


@pytest.mark.usefixtures("published")
def test_filter_by_exam_and_category(client: TestClient) -> None:
    ielts = client.get("/api/v1/resources", params={"exam": "ielts-academic"}).json()
    assert ielts["total"] == 2
    samples = client.get("/api/v1/resources", params={"category": "sample_questions"}).json()
    assert [i["exam_slug"] for i in samples["items"]] == ["bracu-admission"]
    assert client.get("/api/v1/resources", params={"exam": "nope"}).json()["total"] == 0


@pytest.mark.usefixtures("published")
def test_search_and_organization_filters(client: TestClient) -> None:
    scoring = client.get("/api/v1/resources", params={"q": "scoring"}).json()
    assert [i["title"] for i in scoring["items"]] == ["IELTS scoring in detail"]
    # LIKE wildcards in user input are literal, not patterns.
    assert client.get("/api/v1/resources", params={"q": "%%"}).json()["total"] == 0
    assert client.get("/api/v1/resources", params={"q": "IELTS_"}).json()["total"] == 0
    brac = client.get("/api/v1/resources", params={"organization": "BRAC"}).json()
    assert brac["total"] == 1


def test_detail_never_exposes_internal_review_material(
    client: TestClient, seeded_session: Session
) -> None:
    record = seeded_session.scalars(select(ResourceRecord)).first()
    assert record is not None
    _publish(seeded_session, record)
    record.permission_evidence = "Email from rights holder, private"
    record.review_notes = "internal reviewer note"
    record.http_etag = '"internal-etag"'
    record.discovered_url = "https://www.ielts.org/internal-crawl-path"
    seeded_session.flush()
    response = client.get(f"/api/v1/resources/{record.id}")
    assert response.status_code == 200
    body = response.json()
    for hidden in ("permission_evidence", "review_notes", "http_etag", "discovered_url"):
        assert hidden not in body
    assert "private" not in response.text
    assert "internal" not in response.text
    assert body["public_question_bank_eligible"] is False
    assert body["license"]["identifier"] in {"OFFICIAL-REFERENCE-ONLY", "UNKNOWN"}


@pytest.mark.parametrize(
    "hidden", [ReviewStatus.RESTRICTED, ReviewStatus.REJECTED, ReviewStatus.ARCHIVED]
)
def test_hidden_statuses_are_invisible(
    client: TestClient,
    seeded_session: Session,
    published: list[ResourceRecord],
    hidden: ReviewStatus,
) -> None:
    record = published[0]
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


@pytest.mark.usefixtures("published")
def test_resource_pagination_bounds(client: TestClient) -> None:
    body = client.get("/api/v1/resources", params={"page_size": 1, "page": 2}).json()
    assert len(body["items"]) == 1
    assert body["total_pages"] == 4
    assert client.get("/api/v1/resources", params={"page_size": 500}).status_code == 422
