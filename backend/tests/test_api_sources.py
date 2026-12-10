"""Public source directory and taxonomy API."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ReviewStatus
from app.models.resource import Source

ADMIN_ONLY_FIELDS = (
    "crawl_policy",
    "approved_domains",
    "discovery_config",
    "discovery_enabled",
    "robots_status",
    "consecutive_failures",
    "notes",
    "review_notes",
    "metadata_collection_status",
    "suspension_reason",
)


def _all_items(client: TestClient, **params: str) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    page = 1
    while True:
        body = client.get("/api/v1/sources", params={**params, "page": page, "page_size": 100})
        data = body.json()
        items += data["items"]
        if page >= data["total_pages"]:
            return items
        page += 1


def test_directory_hides_commercial_platforms(client: TestClient, seeded_session: Session) -> None:
    items = _all_items(client)
    commercial = seeded_session.scalars(
        select(Source.slug).where(Source.category == "commercial_platform")
    ).all()
    assert commercial
    listed = {i["slug"] for i in items}
    assert listed.isdisjoint(commercial)
    for slug in commercial:
        assert client.get(f"/api/v1/sources/{slug}").status_code == 404


def test_directory_exposes_no_crawl_or_rights_internals(client: TestClient) -> None:
    items = _all_items(client)
    assert items
    for item in items:
        for field in ADMIN_ONLY_FIELDS:
            assert field not in item
        assert item["review_status"] == "discovered"  # nothing is verified yet
    detail = client.get("/api/v1/sources/ielts-official").json()
    for field in ADMIN_ONLY_FIELDS:
        assert field not in detail
    assert detail["public_resource_count"] == 0  # no resource is approved for display


def test_rejected_sources_are_hidden(client: TestClient, seeded_session: Session) -> None:
    source = seeded_session.scalars(select(Source).where(Source.slug == "ielts-official")).one()
    source.review_status = ReviewStatus.REJECTED
    seeded_session.flush()
    assert client.get("/api/v1/sources/ielts-official").status_code == 404


def test_filters(client: TestClient) -> None:
    ielts = _all_items(client, exam="ielts-academic")
    assert "ielts-official" in {i["slug"] for i in ielts}
    universities = _all_items(client, category="university_admission")
    assert universities
    assert all(i["category"] == "university_admission" for i in universities)
    assert client.get("/api/v1/sources", params={"q": "x"}).status_code == 422
    assert client.get("/api/v1/sources", params={"exam": "Not A Slug"}).status_code == 422


def test_taxonomy_lists_codes(offline_client: TestClient) -> None:
    body = offline_client.get("/api/v1/taxonomy").json()
    codes = {e["code"] for e in body["exams"]}
    assert {"ielts-academic", "bracu-admission"} <= codes
    assert body["subjects"]
    assert all(g["code"] for g in body["exam_groups"])
