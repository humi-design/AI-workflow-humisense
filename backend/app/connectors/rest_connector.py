"""Configurable REST connector with SSRF-safe outbound requests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import httpx

from app.connectors.base import (
    AuthResult,
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    FetchResult,
    HealthResult,
    NormalizedRecord,
    RawRecord,
    SyncResult,
)
from app.connectors.config import RestConnectorConfig
from app.connectors.transport import build_http_client, validate_outbound_url
from app.core.errors import BadRequestError
from app.models.enums import ConnectorType, WorkItemPriority

_MAX_RESPONSE_BYTES = 5_000_000
_REDIRECT_CODES = {301, 302, 303, 307, 308}


def _dig(value: Any, path: str | None) -> Any:
    if not path:
        return value
    current = value
    for part in path.split("."):
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _records_from_payload(payload: Any, path: str | None) -> list[Any]:
    value = _dig(payload, path) if path else payload
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("records", "data", "items", "results", "value"):
            candidate = value.get(key)
            if isinstance(candidate, list):
                return candidate
        return [value]
    return []


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(UTC)


def _priority(value: Any) -> WorkItemPriority:
    try:
        return WorkItemPriority(str(value).lower())
    except ValueError:
        return WorkItemPriority.NORMAL


class RestConnector(ConnectorDefinition):
    key = "rest"
    connector_type = ConnectorType.REST
    display_name = "REST API"
    description = "Configurable JSON polling with auth, pagination and SSRF protection."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("api_key", "token", "username", "password")
    supports_polling = True
    config_model = RestConnectorConfig
    status_note = (
        "Operational for documented JSON endpoints. HTTPS is required by default. "
        "Private networks and plain HTTP require explicit administrator policy."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _config(self, context: ConnectorContext) -> RestConnectorConfig:
        return RestConnectorConfig.model_validate(context.config)

    def _headers(self, config: RestConnectorConfig, context: ConnectorContext) -> dict[str, str]:
        headers = {"Accept": "application/json", **config.headers}
        if config.auth_type == "api_key":
            key = context.credentials.get("api_key")
            if not key:
                raise BadRequestError("The REST API key is missing.")
            headers[config.api_key_header] = key
        elif config.auth_type == "bearer":
            token = context.credentials.get("token") or context.credentials.get("api_key")
            if not token:
                raise BadRequestError("The REST bearer token is missing.")
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _request(
        self,
        *,
        context: ConnectorContext,
        config: RestConnectorConfig,
        params: dict[str, str],
    ) -> Any:
        url = urljoin(config.base_url.rstrip("/") + "/", config.path.lstrip("/"))
        require_https = not context.allow_insecure_http
        if self._transport is None:
            await validate_outbound_url(
                url,
                allow_private=context.allow_private_networks,
                require_https=require_https,
            )
        auth = None
        if config.auth_type == "basic":
            username = context.credentials.get("username")
            password = context.credentials.get("password")
            if not username or password is None:
                raise BadRequestError("The REST basic-auth credentials are missing.")
            auth = httpx.BasicAuth(username, password)
        async with build_http_client(
            allow_private=context.allow_private_networks,
            require_https=require_https,
            timeout=config.timeout_seconds,
            transport=self._transport,
        ) as client:
            current_url = url
            origin = httpx.URL(url).copy_with(path="", query=b"", fragment="")
            for _ in range(4):
                headers = self._headers(config, context)
                if current_url != url:
                    headers = {"Accept": "application/json", **config.headers}
                    headers.pop("Authorization", None)
                    headers.pop(config.api_key_header, None)
                response = await client.request(
                    config.method,
                    current_url,
                    params=params if current_url == url else None,
                    headers=headers,
                    auth=auth if current_url == url else None,
                )
                if response.status_code in _REDIRECT_CODES:
                    location = response.headers.get("location")
                    if not location:
                        raise BadRequestError("The REST endpoint returned an invalid redirect.")
                    next_url = urljoin(current_url, location)
                    next_origin = httpx.URL(next_url).copy_with(path="", query=b"", fragment="")
                    if next_origin != origin:
                        raise BadRequestError(
                            "Cross-origin REST redirects are not allowed with credentials."
                        )
                    current_url = next_url
                    if self._transport is None:
                        await validate_outbound_url(
                            current_url,
                            allow_private=context.allow_private_networks,
                            require_https=require_https,
                        )
                    continue
                if response.status_code >= 400:
                    raise BadRequestError(
                        f"The REST endpoint returned HTTP {response.status_code}."
                    )
                if len(response.content) > _MAX_RESPONSE_BYTES:
                    raise BadRequestError("The REST response is too large.")
                try:
                    return response.json()
                except (json.JSONDecodeError, ValueError) as exc:
                    raise BadRequestError("The REST endpoint did not return JSON.") from exc
        raise BadRequestError("The REST endpoint redirected too many times.")

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        config = self._config(context)
        await self._request(context=context, config=config, params=dict(config.query_params))
        return AuthResult(authenticated=True, detail="REST endpoint reachable.")

    async def health(self, context: ConnectorContext) -> HealthResult:
        try:
            await self.authenticate(context)
            return HealthResult(healthy=True, detail="REST endpoint reachable.")
        except Exception as exc:  # noqa: BLE001 - connector health must not raise
            return HealthResult(healthy=False, detail=str(exc))

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        records: list[RawRecord] = []
        next_cursor = cursor
        for _ in range(config.max_pages):
            params = dict(config.query_params)
            if config.page_size_param:
                params[config.page_size_param] = str(config.page_size)
            if config.cursor_param and next_cursor:
                params[config.cursor_param] = next_cursor
            payload = await self._request(context=context, config=config, params=params)
            page = _records_from_payload(payload, config.records_path)
            for item in page:
                if not isinstance(item, dict):
                    item = {"value": item}
                record_id = _dig(item, config.id_field)
                occurred = _dig(item, config.occurred_at_field)
                records.append(
                    RawRecord(
                        payload=item,
                        source=config.source,
                        source_record_id=str(record_id) if record_id is not None else None,
                        event_type=config.event_type,
                        occurred_at=_parse_datetime(occurred),
                    )
                )
            if config.cursor_field:
                next_cursor = _dig(payload, config.cursor_field)
                if not next_cursor or not page:
                    break
            else:
                break
        return FetchResult(records=records, cursor=str(next_cursor) if next_cursor else None)

    async def synchronize(self, context: ConnectorContext, cursor: str | None = None) -> SyncResult:
        result = await self.fetch(context, cursor)
        return SyncResult(records=result.records, cursor=result.cursor)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = self._config(context)
        payload = raw.payload
        field_map = config.field_map

        def field(name: str, fallback: str) -> Any:
            return _dig(payload, field_map.get(name) or fallback)

        record_id = raw.source_record_id or field("id", config.id_field)
        title = field("title", config.title_field) or raw.event_type or config.event_type
        description = field("description", config.description_field)
        return NormalizedRecord(
            source=raw.source or config.source,
            source_record_id=str(record_id or "") or "unknown",
            event_type=raw.event_type or config.event_type,
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=str(title)[:255],
            description=str(description) if description is not None else None,
            priority=_priority(field("priority", "priority")),
            category=(
                str(field("category", "category"))[:80] if field("category", "category") else None
            ),
            payload=payload,
        )
