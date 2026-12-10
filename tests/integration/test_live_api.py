"""End-to-end checks against a *running* API over real HTTP.

Opt-in: runs only when EXAMPILOT_LIVE_API_URL is set (scripts/integration_check.py
starts PostgreSQL-backed uvicorn, sets it, and runs this module).
"""

from __future__ import annotations

import os
import socket

import httpx
import pytest

BASE_URL = os.environ.get("EXAMPILOT_LIVE_API_URL")
pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(BASE_URL is None, reason="EXAMPILOT_LIVE_API_URL not set"),
]


@pytest.fixture(scope="module")
def http() -> httpx.Client:
    assert BASE_URL is not None
    return httpx.Client(base_url=BASE_URL, timeout=10)


def test_ready_reports_migrated_database(http: httpx.Client) -> None:
    response = http.get("/ready")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"


def test_exam_registry_round_trip(http: httpx.Client) -> None:
    listing = http.get("/api/v1/exams", params={"page_size": 100}).json()
    slugs = {item["slug"] for item in listing["items"]}
    assert {"ielts-academic", "ielts-general-training", "bracu-admission"} <= slugs
    detail = http.get("/api/v1/exams/ielts-general-training").json()
    assert [s["slug"] for s in detail["current_version"]["sections"]] == [
        "listening",
        "reading",
        "writing",
        "speaking",
    ]


def test_resources_and_errors_over_http(http: httpx.Client) -> None:
    # Seeded resources have unverified rights, so none may be public (Phase 1.2 policy);
    # the registered sources are listed.
    resources = http.get("/api/v1/resources").json()
    assert resources["total"] == 0
    assert resources["items"] == []
    sources = http.get("/api/v1/sources").json()
    assert sources["total"] >= 1
    missing = http.get("/api/v1/exams/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["request_id"] == missing.headers["x-request-id"]


def test_unavailable_backend_is_a_connection_error() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        free_port = sock.getsockname()[1]
    # Linux refuses immediately (ConnectError); Windows retries the SYN and times out
    # (ConnectTimeout). Clients must treat both as "backend unavailable".
    with pytest.raises((httpx.ConnectError, httpx.ConnectTimeout)):
        httpx.get(f"http://127.0.0.1:{free_port}/health", timeout=2)
