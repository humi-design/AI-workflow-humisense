"""Health, readiness and baseline HTTP contract tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings

EXPECTED_MODULES = {
    "api",
    "core",
    "database",
    "models",
    "schemas",
    "repositories",
    "services",
    "security",
    "connectors",
    "intelligence",
    "llm",
    "ml",
    "agents",
    "workflows",
    "memory",
    "tasks",
}


def test_liveness(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["environment"] == "test"
    assert body["uptime_seconds"] >= 0


def test_readiness_reports_database(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["database"]["latency_ms"] is not None


def test_health_summary(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["checks"]["database"]["status"] == "ok"


def test_readiness_degrades_when_database_is_unreachable(settings: Settings) -> None:
    from sqlalchemy.engine import make_url

    from app.application import create_app

    unreachable = (
        make_url(settings.database_url).set(port=3307).render_as_string(hide_password=False)
    )
    broken = create_app(
        settings.model_copy(update={"database_url": unreachable, "db_require_on_startup": False})
    )
    with TestClient(broken, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"]["status"] == "unavailable"


def test_root_endpoint(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["health"] == "/api/v1/health"
    assert "secret" not in response.text.lower()


def test_meta_lists_modules(client: TestClient) -> None:
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    body = response.json()
    assert body["api_prefix"] == "/api/v1"
    assert EXPECTED_MODULES.issubset(set(body["modules"]))


def test_unknown_route_returns_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"]


def test_request_id_is_reused_when_valid(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "abc12345"})
    assert response.headers["X-Request-ID"] == "abc12345"


def test_request_id_is_replaced_when_invalid(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad id"})
    generated = response.headers["X-Request-ID"]
    assert generated != "bad id"
    assert len(generated) == 32


def test_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_tenant_headers_are_not_trusted(client: TestClient) -> None:
    response = client.get(
        "/api/v1/meta",
        headers={
            "X-Organization-Id": "attacker-org",
            "X-Tenant-Id": "attacker-tenant",
        },
    )
    assert response.status_code == 200
    assert "attacker" not in response.text
