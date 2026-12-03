"""Centralised error handling tests."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application import create_app
from app.core.config import Settings
from app.core.errors import NotFoundError, UnauthorizedError


def build_error_app(settings: Settings) -> FastAPI:
    app = create_app(settings)

    @app.get("/__test__/domain")
    async def domain_error() -> None:
        raise NotFoundError("Widget not found.", details={"widget_id": "w-1"})

    @app.get("/__test__/validate")
    async def validation(count: int) -> dict[str, int]:
        return {"count": count}

    @app.get("/__test__/unhandled")
    async def unhandled() -> None:
        raise RuntimeError("super secret internal detail")

    @app.get("/__test__/unauthorized")
    async def unauthorized() -> None:
        raise UnauthorizedError()

    return app


def test_domain_error_envelope(settings: Settings) -> None:
    with TestClient(build_error_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/__test__/domain")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Widget not found."
    assert error["details"] == {"widget_id": "w-1"}
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_envelope_hides_raw_input(settings: Settings) -> None:
    with TestClient(build_error_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/__test__/validate", params={"count": "not-a-number"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["location"] == "query.count"
    assert "not-a-number" not in response.text


def test_unhandled_error_does_not_leak_details(settings: Settings) -> None:
    with TestClient(build_error_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/__test__/unhandled")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "super secret" not in response.text
    assert error["request_id"]
    assert response.headers["X-Request-ID"] == error["request_id"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_unauthorized_includes_www_authenticate(settings: Settings) -> None:
    with TestClient(build_error_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/__test__/unauthorized")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "unauthorized"
