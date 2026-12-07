"""Canary Labs Views Read API adapter.

Implemented against the documented Canary Read API v2 methods:
``getUserToken``, ``browseNodes``, ``browseTags``, ``browseStatus``,
``getVirtualViews``, ``getAssetTypes``, ``getAssetTypeTags``,
``getAssetInstances``, ``getTagProperties``, ``getAggregates``,
``getQualities``, ``getTagData`` and the live-data token methods.

The adapter is read-only. It never writes to a historian, PLC or machine.
Recorded HTTP fixtures are used in tests; live verification requires a
customer endpoint and credentials and is reported separately.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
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
from app.connectors.transport import build_http_client, validate_outbound_url
from app.core.errors import BadRequestError
from app.models.enums import ConnectorType

logger = logging.getLogger(__name__)

_AUTH_ERRORS = {"BadUserToken", "InvalidUserToken", "TokenExpired", "BadToken"}
_LICENSE_ERRORS = {"BadLicense", "LicenseExpired", "NoLicense"}


def _parse_canary_time(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        normalized = str(value).strip().replace("Z", "+00:00")
        if "." in normalized:
            head, tail = normalized.split(".", 1)
            zone = ""
            for marker in ("+", "-"):
                if marker in tail:
                    tail, zone = tail.split(marker, 1)
                    zone = f"{marker}{zone}"
                    break
            normalized = f"{head}.{tail[:6]}{zone}"
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
    return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed


def _point(value: Any) -> tuple[datetime | None, Any, int | None]:
    """Return (timestamp, value, quality) from a documented array or object."""
    if isinstance(value, (list, tuple)):
        timestamp = _parse_canary_time(value[0] if len(value) > 0 else None)
        reading = value[1] if len(value) > 1 else None
        quality = int(value[2]) if len(value) > 2 and value[2] is not None else None
        return timestamp, reading, quality
    if isinstance(value, dict):
        timestamp = _parse_canary_time(value.get("t") or value.get("time"))
        reading = value.get("v") if "v" in value else value.get("value")
        raw_quality = value.get("q") if "q" in value else value.get("quality")
        try:
            quality = int(raw_quality) if raw_quality is not None else None
        except (TypeError, ValueError):
            quality = None
        return timestamp, reading, quality
    return None, value, None


def _normalize_points(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    points: list[dict[str, Any]] = []
    for item in values:
        timestamp, reading, quality = _point(item)
        if timestamp is None:
            continue
        points.append(
            {
                "timestamp": timestamp.isoformat(),
                "value": reading,
                "quality": quality,
            }
        )
    points.sort(key=lambda item: item["timestamp"])
    return points


class CanaryConnector(ConnectorDefinition):
    key = "canary"
    connector_type = ConnectorType.CANARY
    display_name = "Canary Labs"
    description = "Historian tag and event retrieval from the Canary Views Read API."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("access_token", "api_token", "username", "password")
    supports_polling = True
    config_model = CanaryConnectorConfig
    status_note = (
        "Read API adapter implemented and contract-tested. Live historian verification "
        "requires a customer endpoint and credentials."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._token_cache: dict[str, tuple[str, float]] = {}
        self._quality_cache: dict[int, str] = {}

    def _config(self, context: ConnectorContext) -> CanaryConnectorConfig:
        return CanaryConnectorConfig.model_validate(context.config)

    def _base_url(self, context: ConnectorContext) -> str:
        config = self._config(context)
        if not config.base_url:
            raise BadRequestError("The Canary base URL is required.")
        base = config.base_url.rstrip("/")
        if not base.endswith("/api/v2"):
            base = f"{base}/api/v2"
        return base

    def _access_token(self, context: ConnectorContext) -> str | None:
        token = context.credentials.get("access_token") or context.credentials.get("api_token")
        return token.strip() if token else None

    def _cache_key(self, context: ConnectorContext) -> str:
        config = self._config(context)
        return (
            f"{self._base_url(context)}|{context.credentials.get('username', '')}|"
            f"{config.site_id or ''}"
        )

    def _cached_token(self, context: ConnectorContext) -> str | None:
        item = self._token_cache.get(self._cache_key(context))
        if item and item[1] > time.monotonic():
            return item[0]
        return None

    def _store_token(self, context: ConnectorContext, token: str) -> None:
        ttl = max(30, self._config(context).token_ttl_seconds)
        self._token_cache[self._cache_key(context)] = (token, time.monotonic() + ttl)

    def _clear_token(self, context: ConnectorContext) -> None:
        self._token_cache.pop(self._cache_key(context), None)

    async def _post(
        self,
        context: ConnectorContext,
        endpoint: str,
        payload: dict[str, Any],
        *,
        user_token: str | None = None,
        retries: int = 2,
    ) -> dict[str, Any]:
        config = self._config(context)
        url = f"{self._base_url(context)}/{endpoint.lstrip('/')}"
        if self._transport is None:
            await validate_outbound_url(
                url,
                allow_private=context.allow_private_networks,
                require_https=not context.allow_insecure_http,
            )
        body = dict(payload)
        headers = {"Accept": "application/json"}
        if user_token:
            body["userToken"] = user_token
        elif token := self._access_token(context):
            headers["Authorization"] = f"Bearer {token}"
        last_error: Exception | None = None
        data: dict[str, Any] | None = None
        for attempt in range(retries + 1):
            try:
                async with build_http_client(
                    allow_private=context.allow_private_networks,
                    require_https=not context.allow_insecure_http,
                    timeout=config.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    response = await client.post(url, json=body, headers=headers)
                if response.status_code >= 400:
                    raise BadRequestError(
                        f"The Canary Read API returned HTTP {response.status_code}."
                    )
                data = response.json()
                break
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt >= retries:
                    logger.warning(
                        "canary_request_failed",
                        extra={"event": "canary_request_failed", "endpoint": endpoint},
                    )
                    raise BadRequestError("The Canary Read API could not be reached.") from exc
                await asyncio.sleep(0.25 * (attempt + 1))
            except (ValueError, json.JSONDecodeError) as exc:
                raise BadRequestError("The Canary Read API returned invalid JSON.") from exc
        if data is None:
            raise BadRequestError("The Canary Read API request failed.") from last_error
        status = str(data.get("statusCode") or "")
        if status != "Good":
            errors = [str(item)[:200] for item in (data.get("errors") or [])][:5]
            if status in _LICENSE_ERRORS:
                raise BadRequestError(
                    "The Canary license does not permit this Read API operation.",
                    details={"status": status, "errors": errors},
                )
            raise BadRequestError(
                "The Canary Read API rejected the request.",
                details={"status": status, "errors": errors},
            )
        return data

    async def _user_token(self, context: ConnectorContext) -> str | None:
        if self._access_token(context):
            return None
        cached = self._cached_token(context)
        if cached:
            return cached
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
        self._store_token(context, str(token))
        return str(token)

    async def _authenticated_post(
        self,
        context: ConnectorContext,
        endpoint: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        token = await self._user_token(context)
        try:
            return await self._post(context, endpoint, payload, user_token=token)
        except BadRequestError as exc:
            status = str((exc.details or {}).get("status") or "")
            if status in _AUTH_ERRORS and token:
                self._clear_token(context)
                token = await self._user_token(context)
                return await self._post(context, endpoint, payload, user_token=token)
            raise

    async def revoke_token(self, context: ConnectorContext) -> None:
        token = self._cached_token(context)
        self._clear_token(context)
        if token:
            try:
                await self._post(context, "revokeUserToken", {}, user_token=token, retries=0)
            except BadRequestError:
                logger.info(
                    "canary_token_revoke_failed", extra={"event": "canary_token_revoke_failed"}
                )

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        try:
            await self._authenticated_post(context, "browseNodes", {"path": ""})
            return AuthResult(authenticated=True, detail="Canary Read API reachable.")
        except BadRequestError as exc:
            return AuthResult(authenticated=False, detail=exc.message)

    async def health(self, context: ConnectorContext) -> HealthResult:
        try:
            await self._authenticated_post(context, "browseNodes", {"path": ""})
            return HealthResult(healthy=True, detail="Canary Read API reachable.")
        except BadRequestError as exc:
            return HealthResult(healthy=False, detail=exc.message)

    async def get_views(self, context: ConnectorContext) -> list[str]:
        data = await self._authenticated_post(context, "getVirtualViews", {})
        return [str(item) for item in data.get("views", [])]

    async def browse_nodes(self, context: ConnectorContext, path: str = "") -> dict[str, Any]:
        data = await self._authenticated_post(context, "browseNodes", {"path": path})
        return dict(data.get("nodes") or {})

    async def browse_tags(
        self, context: ConnectorContext, *, limit: int | None = None
    ) -> list[str]:
        config = self._config(context)
        tags: list[str] = []
        continuation: Any = None
        for _ in range(20):
            payload: dict[str, Any] = {
                "path": config.path,
                "deep": config.deep,
                "search": config.search,
                "maxSize": min(config.max_size, 10_000),
            }
            if continuation:
                payload["continuation"] = continuation
            data = await self._authenticated_post(context, "browseTags", payload)
            tags.extend(str(item) for item in data.get("tags", []))
            continuation = data.get("continuation")
            if not continuation or len(tags) >= (limit or config.max_tags):
                break
        return tags[: limit or config.max_tags]

    async def get_tag_properties(
        self, context: ConnectorContext, tags: list[str]
    ) -> dict[str, Any]:
        if not tags:
            return {}
        data = await self._authenticated_post(context, "getTagProperties", {"tags": tags[:500]})
        return dict(data.get("properties") or {})

    async def get_aggregates(self, context: ConnectorContext) -> dict[str, str]:
        data = await self._authenticated_post(context, "getAggregates", {})
        return {str(key): str(value) for key, value in (data.get("aggregates") or {}).items()}

    async def get_qualities(self, context: ConnectorContext, codes: list[int]) -> dict[int, str]:
        missing = sorted({code for code in codes if code not in self._quality_cache})
        if missing:
            data = await self._authenticated_post(
                context, "getQualities", {"qualities": missing[:500]}
            )
            for key, value in (data.get("qualities") or {}).items():
                try:
                    self._quality_cache[int(key)] = str(value)
                except (TypeError, ValueError):
                    continue
        return {code: self._quality_cache.get(code, str(code)) for code in codes}

    async def _quality_labels(
        self, context: ConnectorContext, points: list[dict[str, Any]]
    ) -> dict[int, str]:
        codes = sorted({point["quality"] for point in points if point.get("quality") is not None})
        if not codes:
            return {}
        try:
            return await self.get_qualities(context, codes)
        except BadRequestError:
            return {}

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        tags = list(config.tags) or await self.browse_tags(context)
        if not tags:
            return FetchResult(records=[])

        payload: dict[str, Any] = {
            "tags": tags[:500],
            "includeQuality": config.include_quality,
            "maxSize": config.max_size,
        }
        if config.start_time:
            payload["startTime"] = config.start_time
        elif cursor:
            try:
                cursor_data = json.loads(cursor)
            except (TypeError, ValueError):
                cursor_data = {"startTime": cursor}
            if isinstance(cursor_data, dict):
                payload.update(
                    {
                        key: value
                        for key, value in cursor_data.items()
                        if key in {"startTime", "continuation"}
                    }
                )
            elif isinstance(cursor_data, list):
                payload["continuation"] = cursor_data
        if config.end_time:
            payload["endTime"] = config.end_time
        if config.aggregate_name:
            payload["aggregateName"] = config.aggregate_name
        if config.aggregate_interval:
            payload["aggregateInterval"] = config.aggregate_interval
        if config.include_bounds:
            payload["includeBounds"] = True

        data = await self._authenticated_post(context, "getTagData", payload)
        records: list[RawRecord] = []
        for tag, values in (data.get("data") or {}).items():
            points = _normalize_points(values)
            if not points:
                continue
            labels = await self._quality_labels(context, points)
            for point in points:
                if point["quality"] is not None:
                    point["quality_label"] = labels.get(point["quality"], str(point["quality"]))
            latest = points[-1]
            occurred = _parse_canary_time(latest["timestamp"])
            if occurred is None:
                continue
            records.append(
                RawRecord(
                    payload={
                        "tag": tag,
                        "site_id": config.site_id,
                        "values": points,
                        "quality_included": config.include_quality,
                        "freshness_seconds": max(
                            0.0,
                            (datetime.now(UTC).replace(tzinfo=None) - occurred).total_seconds(),
                        ),
                    },
                    source="canary",
                    source_record_id=f"{tag}:{latest['timestamp']}",
                    event_type="canary.tag_data",
                    occurred_at=occurred,
                )
            )
        next_cursor = None
        continuation = data.get("continuation")
        if continuation:
            next_cursor = json.dumps({"continuation": continuation}, separators=(",", ":"))
        return FetchResult(records=records, cursor=next_cursor)

    async def get_live_data(
        self, context: ConnectorContext, *, tags: list[str] | None = None, mode: str = "LastValue"
    ) -> dict[str, Any]:
        config = self._config(context)
        selected = tags or list(config.tags) or (await self.browse_tags(context))[:50]
        if not selected:
            return {}
        token_data = await self._authenticated_post(
            context,
            "getLiveDataToken",
            {"tags": selected, "mode": mode, "includeQuality": config.include_quality},
        )
        live_token = token_data.get("liveDataToken")
        if not live_token:
            raise BadRequestError("Canary did not return a live-data token.")
        try:
            data = await self._authenticated_post(
                context, "getLiveData", {"liveDataToken": live_token}
            )
        finally:
            try:
                await self._authenticated_post(
                    context, "revokeLiveDataToken", {"liveDataToken": live_token}
                )
            except BadRequestError:
                logger.info(
                    "canary_live_token_revoke_failed",
                    extra={"event": "canary_live_token_revoke_failed"},
                )
        return {
            str(tag): _normalize_points(values) for tag, values in (data.get("data") or {}).items()
        }

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = self._config(context)
        tag = str(raw.payload.get("tag") or "unknown")
        values = raw.payload.get("values") or []
        qualities = sorted(
            {
                str(point.get("quality_label"))
                for point in values
                if point.get("quality_label") is not None
            }
        )
        latest = values[-1] if values else None
        freshness = raw.payload.get("freshness_seconds")
        detail = f"{len(values)} reading(s) from {config.site_id or 'historian'}"
        if qualities:
            detail += f"; quality {', '.join(qualities[:5])}"
        if freshness is not None:
            detail += f"; latest age {round(float(freshness), 1)}s"
        return NormalizedRecord(
            source="canary",
            source_record_id=raw.source_record_id or f"{tag}:{datetime.now(UTC).isoformat()}",
            event_type="canary.tag_data",
            occurred_at=raw.occurred_at or datetime.now(UTC).replace(tzinfo=None),
            title=f"Canary tag {tag}",
            description=detail,
            category="industrial_telemetry",
            payload={
                "tag": tag,
                "site_id": config.site_id,
                "values": values,
                "latest": latest,
                "quality_included": config.include_quality,
                "freshness_seconds": freshness,
            },
        )
