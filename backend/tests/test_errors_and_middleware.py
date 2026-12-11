"""Error-contract consistency, request IDs, security headers and CORS. No database needed."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.errors import ConflictError
from app.core.request_context import accept_or_generate
from app.main import create_app
from tests.conftest import make_settings


@pytest.fixture
def app() -> FastAPI:
    application = create_app(make_settings(cors_allow_origin_regex=r"^http://localhost(:[0-9]+)?$"))

    @application.get("/boom")
    def boom() -> None:
        raise RuntimeError("internal detail: password=hunter2 at /srv/secret.py")

    @application.get("/conflict")
    def conflict() -> None:
        raise ConflictError("Already exists.")

    @application.get("/teapot")
    def teapot() -> None:
        raise HTTPException(status_code=418, detail={"internal": "object"})

    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def assert_error_shape(body: dict[str, object], code: str) -> None:
    assert set(body) == {"error"}
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert isinstance(error["request_id"], str)


def test_unhandled_exception_is_sanitised(client: TestClient) -> None:
    response = client.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert_error_shape(body, "internal_error")
    assert "hunter2" not in response.text
    assert "secret.py" not in response.text
    assert "Traceback" not in response.text
    assert response.headers["X-Request-ID"] == body["error"]["request_id"]


def test_app_error_maps_to_status_and_code(client: TestClient) -> None:
    response = client.get("/conflict")
    assert response.status_code == 409
    assert_error_shape(response.json(), "conflict")


def test_non_string_http_exception_detail_is_not_echoed(client: TestClient) -> None:
    response = client.get("/teapot")
    assert response.status_code == 418
    assert "internal" not in response.text


def test_unknown_route_and_method_use_error_contract(client: TestClient) -> None:
    assert_error_shape(client.get("/does-not-exist").json(), "not_found")
    response = client.post("/health")
    assert response.status_code == 405
    assert_error_shape(response.json(), "method_not_allowed")


def test_valid_request_id_is_propagated(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "client-req-12345"})
    assert response.headers["X-Request-ID"] == "client-req-12345"


@pytest.mark.parametrize("bad", ["short", "has spaces in it", "x" * 200, "inject\r\nheader"])
def test_malformed_request_id_is_replaced(bad: str) -> None:
    generated = accept_or_generate(bad)
    assert generated != bad
    assert len(generated) == 32


def test_security_headers_present(client: TestClient) -> None:
    headers = client.get("/health").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in headers  # only in production


def test_docs_are_not_blocked_by_api_csp(client: TestClient) -> None:
    response = client.get("/docs")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers


def test_cors_allows_configured_origin_only(client: TestClient) -> None:
    ok = client.options(
        "/api/v1/version",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = client.options(
        "/api/v1/version",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_production_disables_docs_and_enables_hsts() -> None:
    app = create_app(
        make_settings(
            environment="production",
            database_url="postgresql://app:Str0ng-Random-Value@db/exampilot",
            log_level="INFO",
            auth_token_secret="s" * 40,
        )
    )
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/").json()["docs"] is None
        assert "Strict-Transport-Security" in client.get("/health").headers
