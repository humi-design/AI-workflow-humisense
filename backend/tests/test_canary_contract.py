"""Canary Read API contract tests using documented response shapes."""

from __future__ import annotations

import json

import httpx
import pytest

from app.connectors.base import ConnectorContext
from app.connectors.canary_connector import CanaryConnector
from app.connectors.canary_contract import (
    CanaryApiError,
    normalize_quality,
    parse_canary_timestamp,
)
from app.connectors.canary_simulated import CanarySimulatedConnector


def _context(*, credentials: dict[str, str] | None = None, **config: object) -> ConnectorContext:
    values = {
        "base_url": "https://canary.example",
        "site_id": "plant-a",
        "auth_method": "auto",
        "retry_backoff_seconds": 0,
        "max_retries": 1,
        "tags": ["Plant.Line1.Temperature"],
        "include_quality": True,
        "max_size": 100,
    }
    values.update(config)
    return ConnectorContext(
        organization_id="org-canary",
        connector_id="connector-canary",
        config=values,
        credentials=credentials or {"access_token": "test-access-token"},
    )


def test_parse_documented_timestamp_with_seven_fraction_digits() -> None:
    parsed, text = parse_canary_timestamp("2017-09-01T12:00:00.1234567-05:00")
    assert text == "2017-09-01T12:00:00.1234567-05:00"
    assert parsed.isoformat() == "2017-09-01T17:00:00.123456"


def test_quality_never_maps_unknown_to_good() -> None:
    assert normalize_quality(192, "Good") == "GOOD"
    assert normalize_quality(32768, "No Data") == "MISSING"
    assert normalize_quality(0, "Bad") == "BAD"
    assert normalize_quality(999, "Vendor specific") == "UNKNOWN"
    assert normalize_quality(None, None) == "UNKNOWN"


@pytest.mark.asyncio
async def test_access_token_get_tag_data_uses_documented_arrays() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-access-token"
        if request.url.path.endswith("/getTagData"):
            body = json.loads(request.content)
            assert body["tags"] == ["Plant.Line1.Temperature"]
            assert body["startTime"] == "2026-12-07T00:00:00+00:00"
            return httpx.Response(
                200,
                json={
                    "statusCode": "Good",
                    "errors": [],
                    "data": {
                        "Plant.Line1.Temperature": [
                            ["2026-12-07T01:00:00.0000000+00:00", 42.1, 192],
                            ["2026-12-07T01:01:00.0000000+00:00", 42.4, 192],
                        ]
                    },
                    "continuation": ["next-page"],
                },
            )
        if request.url.path.endswith("/getQualities"):
            return httpx.Response(
                200,
                json={"statusCode": "Good", "errors": [], "qualities": {"192": "Good"}},
            )
        return httpx.Response(404, json={"statusCode": "Errors", "errors": ["unknown"]})

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    batch = await connector.get_tag_data(
        _context(), ["Plant.Line1.Temperature"], start_time="2026-12-07T00:00:00+00:00"
    )
    points = batch.data["Plant.Line1.Temperature"]
    assert [point.value for point in points] == [42.1, 42.4]
    assert points[-1].quality_description == "Good"
    assert batch.continuation == ["next-page"]


@pytest.mark.asyncio
async def test_windows_authentication_refreshes_expired_user_token() -> None:
    calls = {"getUserToken": 0, "browseNodes": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUserToken"):
            calls["getUserToken"] += 1
            return httpx.Response(
                200,
                json={
                    "statusCode": "Good",
                    "errors": [],
                    "userToken": f"token-{calls['getUserToken']}",
                },
            )
        if request.url.path.endswith("/browseNodes"):
            calls["browseNodes"] += 1
            body = json.loads(request.content)
            if calls["browseNodes"] == 1:
                assert body["userToken"] == "token-1"
                return httpx.Response(
                    200, json={"statusCode": "BadUserToken", "errors": ["expired"]}
                )
            assert body["userToken"] == "token-2"
            return httpx.Response(200, json={"statusCode": "Good", "errors": [], "nodes": {}})
        return httpx.Response(404)

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    context = _context(
        credentials={"username": "operator", "password": "secret"},
        auth_method="windows",
    )
    result = await connector.authenticate(context)
    assert result.authenticated is True
    assert calls["getUserToken"] == 2


@pytest.mark.asyncio
async def test_license_error_is_classified_without_secret_leakage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"statusCode": "BadLicense", "errors": ["Views service is not licensed"]},
        )

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    report = await connector.test_connection(_context())
    assert report["error_category"] == "license"
    assert "test-access-token" not in str(report)


@pytest.mark.asyncio
async def test_live_data_token_lifecycle_uses_continuation() -> None:
    state = {"polled": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getLiveDataToken"):
            body = json.loads(request.content)
            assert body["mode"] == "AllValues"
            return httpx.Response(
                200, json={"statusCode": "Good", "errors": [], "liveDataToken": "live-1"}
            )
        if request.url.path.endswith("/getLiveData"):
            state["polled"] += 1
            body = json.loads(request.content)
            assert body["liveDataToken"] == "live-1"
            if state["polled"] == 2:
                assert body["continuation"] == ["7", "1"]
            return httpx.Response(
                200,
                json={
                    "statusCode": "Good",
                    "errors": [],
                    "data": {"Plant.Line1.Temperature": [["2026-12-07T01:00:00Z", 42.1]]},
                    "continuation": ["7", "1"],
                },
            )
        if request.url.path.endswith("/revokeLiveDataToken"):
            return httpx.Response(200, json={"statusCode": "Good", "errors": []})
        if request.url.path.endswith("/getQualities"):
            return httpx.Response(200, json={"statusCode": "Good", "errors": [], "qualities": {}})
        return httpx.Response(404)

    connector = CanaryConnector(transport=httpx.MockTransport(handler))
    context = _context()
    token = await connector.get_live_data_token(context, ["Plant.Line1.Temperature"])
    first = await connector.get_live_data(context, token)
    second = await connector.get_live_data(context, token, continuation=first.continuation)
    assert second.continuation == ["7", "1"]
    await connector.revoke_live_data_token(context, token)


@pytest.mark.asyncio
async def test_simulated_adapter_is_clearly_labelled() -> None:
    connector = CanarySimulatedConnector()
    context = _context(
        credentials={"placeholder": "none"},
        auth_method="anonymous",
        base_url="simulated://canary",
        scenario="mixed",
        seed=7,
        history_hours=1,
        sample_interval_seconds=300,
        tags=[],
    )
    tags, _ = await connector.browse_all_tags(context)
    assert tags
    latest = await connector.get_latest(context, tags[:2])
    assert latest.data
    assert connector._auth_method(context) == "anonymous"
    raw = await connector.fetch(context)
    assert raw.records
    normalized = connector.normalize(context, raw.records[0])
    assert normalized.source == "canary-simulated"
    assert normalized.payload["simulated"] is True


def test_error_has_machine_readable_category() -> None:
    error = CanaryApiError("Denied", category="license", status="BadLicense")
    assert error.details["category"] == "license"
    assert error.details["status"] == "BadLicense"
