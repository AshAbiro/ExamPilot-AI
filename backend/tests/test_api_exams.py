"""Examination registry API: listing, filtering, pagination, detail and validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

SEEDED_EXAMS = 8


def test_list_returns_seeded_registry(client: TestClient) -> None:
    body = client.get("/api/v1/exams").json()
    assert body["total"] == SEEDED_EXAMS
    assert body["page"] == 1
    assert body["total_pages"] == 1
    slugs = {item["slug"] for item in body["items"]}
    assert {"ielts-academic", "ielts-general-training", "bracu-admission", "uiu-admission"} <= slugs
    assert all(item["record_origin"] == "development_seed" for item in body["items"])


def test_list_is_sorted_by_name(client: TestClient) -> None:
    names = [i["name"] for i in client.get("/api/v1/exams").json()["items"]]
    assert names == sorted(names)


def test_pagination(client: TestClient) -> None:
    first = client.get("/api/v1/exams", params={"page_size": 3}).json()
    third = client.get("/api/v1/exams", params={"page_size": 3, "page": 3}).json()
    beyond = client.get("/api/v1/exams", params={"page_size": 3, "page": 4}).json()
    assert first["total_pages"] == 3
    assert len(first["items"]) == 3
    assert len(third["items"]) == SEEDED_EXAMS - 6
    assert beyond["items"] == []
    assert beyond["total"] == SEEDED_EXAMS
    all_slugs = [
        i["slug"]
        for p in (1, 2, 3)
        for i in client.get("/api/v1/exams", params={"page_size": 3, "page": p}).json()["items"]
    ]
    assert len(all_slugs) == len(set(all_slugs)) == SEEDED_EXAMS


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"category": "language_proficiency"}, {"ielts-academic", "ielts-general-training"}),
        ({"family": "ielts"}, {"ielts-academic", "ielts-general-training"}),
        ({"language": "en"}, {"ielts-academic", "ielts-general-training"}),
        (
            {"verification_status": "partially_verified"},
            {"ielts-academic", "ielts-general-training"},
        ),
        ({"q": "brac"}, {"bracu-admission"}),
        ({"q": "General Training"}, {"ielts-general-training"}),
        ({"q": "%"}, set()),  # LIKE wildcards are matched literally
        ({"q": "_"}, set()),
    ],
)
def test_filters(client: TestClient, params: dict[str, str], expected: set[str]) -> None:
    body = client.get("/api/v1/exams", params=params).json()
    assert {i["slug"] for i in body["items"]} == expected
    assert body["total"] == len(expected)


def test_university_admissions_are_unverified_and_planned(client: TestClient) -> None:
    body = client.get("/api/v1/exams", params={"category": "university_admission"}).json()
    assert body["total"] == 6
    for item in body["items"]:
        assert item["verification_status"] == "unverified"
        assert item["availability_status"] == "planned"


def test_detail_includes_sourced_sections(client: TestClient) -> None:
    body = client.get("/api/v1/exams/ielts-academic").json()
    assert body["provider_name"].startswith("IELTS Partners")
    current = body["current_version"]
    assert current["is_current"] is True
    sections = {s["slug"]: s for s in current["sections"]}
    assert list(sections) == ["listening", "reading", "writing", "speaking"]
    assert sections["reading"]["duration_minutes"] == 60
    assert sections["speaking"]["duration_minutes"] is None  # a range, not invented
    # The en dash is quoted verbatim from ielts.org.
    assert sections["speaking"]["duration_notes"] == "11–14 minutes"  # noqa: RUF001
    assert all(s["source_url"].startswith("https://ielts.org/") for s in sections.values())
    assert [s["slug"] for s in body["subjects"]] == ["english-language"]
    assert body["source_references"][0]["url"].startswith("https://ielts.org/")


def test_unverified_exam_has_no_invented_format(client: TestClient) -> None:
    body = client.get("/api/v1/exams/nsu-admission").json()
    assert body["current_version"] is None
    assert body["versions"] == []
    assert body["supported_languages"] == []


def test_unknown_exam_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/exams/not-an-exam")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/exams/UPPER",
        "/api/v1/exams/bad_slug",
        "/api/v1/exams/-leading",
        "/api/v1/exams/" + "a" * 81,
    ],
)
def test_invalid_slug_is_422(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["path", "exam_slug"]
    assert "input" not in error["details"][0]


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page_size": 0},
        {"page_size": 101},
        {"category": "not-a-category"},
        {"language": "english"},
        {"q": "x" * 101},
    ],
)
def test_invalid_query_parameters_are_422(client: TestClient, params: dict[str, object]) -> None:
    assert client.get("/api/v1/exams", params=params).status_code == 422


def test_empty_registry(empty_client: TestClient) -> None:
    body = empty_client.get("/api/v1/exams").json()
    assert body == {"items": [], "page": 1, "page_size": 20, "total": 0, "total_pages": 0}
