"""Canary Labs Views Read API adapter.

Implemented against the documented Canary Read API v2 endpoints:
``getUserToken``, ``browseTags`` and ``getTagData``. A live historian is not
available in this environment, so the adapter is verified with recorded
fixtures; real hardware verification remains blocked.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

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
)
from app.connectors.config import CanaryConnectorConfig
from app.core.errors import BadRequestError
from app.models.enums import ConnectorType

logger = logging.getLogger(__name__)


def _parse_canary_time(value: str) -> datetime:
    normalized = value.strip().replace("Z", "+00:00")
    if "." in normalized:
        head, tail = normalized.split(".", 1)
        zone = ""
        for marker in ("+", "-"):
            if marker in tail:
                tail, zone = tail.split(marker, 1)
                zone = f"{marker}{zone}"
                break
        normalized = f"{head}.{tail[:6]}{zone}"
    parsed = datetime.fromisoformat(normalized)
    return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed


class CanaryConnector(ConnectorDefinition):
    key = "canary"
    connector_type = ConnectorType.CANARY
    display_name = "Canary Labs"
    description = "Historian tag and event retrieval from the Canary Views Read API."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("api_token", "username", "password")
    supports_polling = True
    config_model = CanaryConnectorConfig
    status_note = (
        "Read API adapter implemented and fixture-tested. Live historian "
        "verification is blocked until a Canary endpoint and API token are provided."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _base_url(self, context: ConnectorContext) -> str:
        config = CanaryConnectorConfig.model_validate(context.config)
        if not config.base_url:
            raise BadRequestError("The Canary base URL is required.")
        return config.base_url.rstrip("/")

    def _token(self, context: ConnectorContext) -> str | None:
        token = context.credentials.get("api_token")
        return token.strip() if token else None

    async def _post(
        self,
        context: ConnectorContext,
        endpoint: str,
        payload: dict[str, Any],
        *,
        user_token: str | None = None,
    ) -> dict[str, Any]:
        body = dict(payload)
        headers = {"Accept": "application/json"}
        if user_token:
            body["userToken"] = user_token
        elif token := self._token(context):
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url(context),
                timeout=20.0,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = await client.post(f"/api/v2/{endpoint}", json=body, headers=headers)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "canary_request_failed",
                extra={"event": "canary_request_failed", "endpoint": endpoint},
            )
            raise BadRequestError("The Canary Read API request failed.") from exc
        if data.get("statusCode") != "Good":
            errors = data.get("errors") or []
            raise BadRequestError(
                "The Canary Read API rejected the request.",
                details={"errors": errors[:5]},
            )
        return data

    async def _user_token(self, context: ConnectorContext) -> str | None:
        if self._token(context):
            return None
        username = context.credentials.get("username")
        password = context.credentials.get("password")
        if not username or not password:
            return None
        data = await self._post(
            context,
            "getUserToken",
            {"username": username, "password": password, "application": "Humisense Brain"},
        )
        token = data.get("userToken")
        if not token:
            raise BadRequestError("Canary did not return a user token.")
        return str(token)

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        try:
            user_token = await self._user_token(context)
            await self._post(context, "browseNodes", {"path": ""}, user_token=user_token)
            return AuthResult(authenticated=True, detail="Canary Read API reachable.")
        except BadRequestError as exc:
            return AuthResult(authenticated=False, detail=exc.message)

    async def health(self, context: ConnectorContext) -> HealthResult:
        try:
            user_token = await self._user_token(context)
            await self._post(context, "browseNodes", {"path": ""}, user_token=user_token)
            return HealthResult(healthy=True, detail="Canary Read API reachable.")
        except BadRequestError as exc:
            return HealthResult(healthy=False, detail=exc.message)

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = CanaryConnectorConfig.model_validate(context.config)
        user_token = await self._user_token(context)
        tags = list(config.tags)
        if not tags:
            browse = await self._post(
                context,
                "browseTags",
                {
                    "path": config.path,
                    "deep": config.deep,
                    "search": config.search,
                    "maxSize": min(config.max_size, 500),
                },
                user_token=user_token,
            )
            tags = [str(tag) for tag in browse.get("tags", [])][:50]
        if not tags:
            return FetchResult(records=[])

        payload: dict[str, Any] = {
            "tags": tags,
            "includeQuality": config.include_quality,
            "maxSize": config.max_size,
        }
        if config.start_time:
            payload["startTime"] = config.start_time
        elif cursor:
            payload["startTime"] = cursor
        if config.end_time:
            payload["endTime"] = config.end_time
        if config.aggregate_name:
            payload["aggregateName"] = config.aggregate_name
        if config.aggregate_interval:
            payload["aggregateInterval"] = config.aggregate_interval
        data = await self._post(context, "getTagData", payload, user_token=user_token)

        records: list[RawRecord] = []
        for tag, values in (data.get("data") or {}).items():
            points = values if isinstance(values, list) else []
            if not points:
                continue
            last = points[-1]
            records.append(
                RawRecord(
                    payload={
                        "tag": tag,
                        "site_id": config.site_id,
                        "values": points,
                        "quality_included": config.include_quality,
                    },
                    source="canary",
                    source_record_id=f"{tag}:{last.get('t', '')}",
                    event_type="canary.tag_data",
                    occurred_at=_parse_canary_time(str(last["t"])),
                )
            )
        return FetchResult(records=records)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = CanaryConnectorConfig.model_validate(context.config)
        tag = str(raw.payload.get("tag") or "unknown")
        values = raw.payload.get("values") or []
        return NormalizedRecord(
            source="canary",
            source_record_id=raw.source_record_id or f"{tag}:{datetime.now(UTC).isoformat()}",
            event_type="canary.tag_data",
            occurred_at=raw.occurred_at or datetime.now(UTC).replace(tzinfo=None),
            title=f"Canary tag {tag}",
            description=f"{len(values)} reading(s) from {config.site_id or 'historian'}.",
            payload=raw.payload,
        )
