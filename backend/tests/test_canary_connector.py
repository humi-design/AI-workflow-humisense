"""Canary Read API adapter tests using recorded API-shaped fixtures."""

from __future__ import annotations

import httpx
import pytest

from app.connectors.base import ConnectorContext
from app.connectors.canary_connector import CanaryConnector


def _context(*, tags: list[str] | None = None) -> ConnectorContext:
    return ConnectorContext(
        organization_id="org-canary",
        connector_id="connector-canary",
        config={
            "base_url": "https://canary.example",
            "site_id": "plant-a",
            "tags": tags or ["Plant.Line1.Temperature"],
            "include_quality": True,
            "max_size": 100,
        },
        credentials={"api_token": "test-api-token"},
    )


@pytest.mark.asyncio
async def test_canary_authenticate_and_fetch_tag_data() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-api-token"
        if request.url.path.endswith("/browseNodes"):
            return httpx.Response(
                200,
                json={"statusCode": "Good", "errors": [], "nodes": {}},
            )
        if request.url.path.endswith("/getTagData"):
            body = __import__("json").loads(request.content)
            assert body["tags"] == ["Plant.Line1.Temperature"]
            return httpx.Response(
                200,
                json={
                    "statusCode": "Good",
                    "errors": [],
                    "data": {
                        "Plant.Line1.Temperature": [
                            {"t": "2026-12-07T01:00:00.0000000+00:00", "v": 42.1, "q": 192},
                            {"t": "2026-12-07T01:01:00.0000000+00:00", "v": 42.4, "q": 192},
                        ]
                    },
                },
            )
        return httpx.Response(404, json={"statusCode": "Errors", "errors": ["unknown"]})

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    context = _context()
    auth = await connector.authenticate(context)
    assert auth.authenticated is True

    result = await connector.fetch(context)
    assert len(result.records) == 1
    record = result.records[0]
    assert record.source == "canary"
    assert record.source_record_id.startswith("Plant.Line1.Temperature:")
    normalized = connector.normalize(context, record)
    assert normalized.title == "Canary tag Plant.Line1.Temperature"
    assert normalized.occurred_at.isoformat() == "2026-12-07T01:01:00"


@pytest.mark.asyncio
async def test_canary_rejects_api_errors_without_leaking_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"statusCode": "BadUserToken", "errors": ["token expired"]},
        )

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    auth = await connector.authenticate(_context())
    assert auth.authenticated is False
    assert "test-api-token" not in (auth.detail or "")
