"""Root, liveness, readiness and version endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import __version__


def test_root(offline_client: TestClient) -> None:
    body = offline_client.get("/").json()
    assert body == {
        "name": "ExamPilot AI API",
        "version": __version__,
        "api": "/api/v1",
        "docs": "/docs",
    }


def test_health_does_not_need_database(offline_client: TestClient) -> None:
    response = offline_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version(offline_client: TestClient) -> None:
    assert offline_client.get("/api/v1/version").json() == {
        "api_version": "v1",
        "app_version": __version__,
        "git_sha": None,
    }


def test_ready_returns_503_without_leaking_connection_details(offline_client: TestClient) -> None:
    response = offline_client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"] == {"status": "error", "detail": "database unreachable"}
    assert "secret-pw" not in response.text
    assert "nobody" not in response.text
    assert "127.0.0.1" not in response.text


def test_ready_when_database_migrated(empty_client: TestClient) -> None:
    response = empty_client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["migrations"]["status"] == "ok"


def test_openapi_documents_error_contract(offline_client: TestClient) -> None:
    spec = offline_client.get("/openapi.json").json()
    assert "/api/v1/exams" in spec["paths"]
    assert "/api/v1/resources/{resource_id}" in spec["paths"]
    assert "ErrorResponse" in spec["components"]["schemas"]
