"""Milestone G tests: X-Request-ID correlation header & observability middleware."""

from fastapi.testclient import TestClient

from backend.main import app


def test_request_id_correlation_header():
    client = TestClient(app)

    r_auto = client.get("/api/v1/health")
    assert r_auto.status_code == 200
    assert "x-request-id" in r_auto.headers
    assert len(r_auto.headers["x-request-id"]) >= 8

    custom_id = "orbit-trace-12345"
    r_echo = client.get("/api/v1/health", headers={"X-Request-ID": custom_id})
    assert r_echo.status_code == 200
    assert r_echo.headers["x-request-id"] == custom_id
