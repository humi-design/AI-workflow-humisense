"""Canary Labs Views Read API 21.4 adapter.

Contracts come from the official Read API 21.4 documentation at
https://readapi.canarylabs.com/21.4/ . The adapter is read-only. It never
writes to a historian, PLC or machine.

Authentication is anonymous access, a Windows-account token from
``getUserToken``, or an administrator-configured ``accessToken`` sent as a
bearer token. User and live-data tokens expire after five minutes of
inactivity, so the token cache expires earlier.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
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
from app.connectors.canary_contract import (
    CanaryApiError,
    CanaryDiscoveryResult,
    CanaryLiveBatch,
    CanaryPoint,
    CanaryTagDataBatch,
    continuation,
    normalise_points,
    normalize_quality,
)
from app.connectors.config import CanaryConnectorConfig
from app.connectors.transport import build_http_client, validate_outbound_url
from app.core.errors import BadRequestError
from app.models.enums import ConnectorType

logger = logging.getLogger(__name__)

_AUTH_STATUSES = {"BadUserToken", "BadLiveDataToken"}
_LICENSE_STATUSES = {"BadLicense"}


class CanaryConnector(ConnectorDefinition):
    key = "canary"
    connector_type = ConnectorType.CANARY
    display_name = "Canary Labs"
    description = (
        "Read-only historian discovery and time-series retrieval via the Canary Views Read API."
    )
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("access_token", "username", "password")
    supports_polling = True
    config_model = CanaryConnectorConfig
    status_note = (
        "Read API 21.4 adapter implemented and fixture-tested. A live historian "
        "connection requires an authorized endpoint, credentials and license."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._token_cache: dict[str, tuple[str, float]] = {}
        self._quality_cache: dict[int, str] = {}

    # ------------------------------------------------------------------
    # Configuration and authentication
    # ------------------------------------------------------------------
    def _config(self, context: ConnectorContext) -> CanaryConnectorConfig:
        return CanaryConnectorConfig.model_validate(context.config)

    def _base_url(self, context: ConnectorContext) -> str:
        config = self._config(context)
        raw = (config.base_url or "").strip()
        if not raw and config.historian_host:
            host = config.historian_host.strip()
            if "://" not in host:
                host = f"https://{host}"
            if config.historian_port and ":" not in host.split("://", 1)[1]:
                host = f"{host}:{config.historian_port}"
            raw = host
        if not raw:
            raise BadRequestError("The Canary historian hostname or base URL is required.")
        if "://" not in raw:
            raw = f"https://{raw}"
        base = raw.rstrip("/")
        if not base.endswith("/api/v2"):
            base = f"{base}/api/v2"
        return base

    def _access_token(self, context: ConnectorContext) -> str | None:
        token = (
            context.credentials.get("access_token")
            or context.credentials.get("api_token")
            or context.credentials.get("token")
        )
        return token.strip() if token else None

    def _auth_method(self, context: ConnectorContext) -> str:
        configured = self._config(context).auth_method
        if configured != "auto":
            return configured
        if self._access_token(context):
            return "access_token"
        if context.credentials.get("username") and context.credentials.get("password"):
            return "windows"
        return "anonymous"

    def _cache_key(self, context: ConnectorContext) -> str:
        config = self._config(context)
        return (
            f"{context.organization_id}|{context.connector_id}|"
            f"{self._base_url(context)}|{self._auth_method(context)}|"
            f"{context.credentials.get('username', '')}|{config.site_id or ''}"
        )

    def _cached_token(self, context: ConnectorContext) -> str | None:
        item = self._token_cache.get(self._cache_key(context))
        if item and item[1] > time.monotonic():
            return item[0]
        return None

    def _store_token(self, context: ConnectorContext, token: str) -> None:
        ttl = min(max(30, self._config(context).token_ttl_seconds), 295)
        self._token_cache[self._cache_key(context)] = (token, time.monotonic() + ttl)

    def _clear_token(self, context: ConnectorContext) -> None:
        self._token_cache.pop(self._cache_key(context), None)

    async def _user_token(self, context: ConnectorContext) -> str | None:
        method = self._auth_method(context)
        if method in {"anonymous", "access_token"}:
            return None
        cached = self._cached_token(context)
        if cached:
            return cached
        username = context.credentials.get("username")
        password = context.credentials.get("password")
        if not username or not password:
            raise CanaryApiError(
                "Canary Windows authentication requires a username and password.",
                category="configuration",
            )
        data = await self._post(
            context,
            "getUserToken",
            {"username": username, "password": password, "application": "Humisense Brain"},
        )
        token = data.get("userToken")
        if not token:
            raise CanaryApiError("Canary did not return a user token.", category="authentication")
        self._store_token(context, str(token))
        return str(token)

    async def revoke_token(self, context: ConnectorContext) -> None:
        token = self._cached_token(context)
        self._clear_token(context)
        if not token:
            return
        try:
            await self._post(context, "revokeUserToken", {}, user_token=token, retries=0)
        except CanaryApiError:
            logger.info("canary_token_revoke_failed", extra={"event": "canary_token_revoke_failed"})

    # ------------------------------------------------------------------
    # HTTP transport
    # ------------------------------------------------------------------
    def _verify(self, config: CanaryConnectorConfig) -> bool | str:
        return config.tls_ca_cert_path or config.tls_verify

    async def _post(
        self,
        context: ConnectorContext,
        endpoint: str,
        payload: dict[str, Any],
        *,
        user_token: str | None = None,
        retries: int | None = None,
    ) -> dict[str, Any]:
        data, _ = await self._post_timed(
            context, endpoint, payload, user_token=user_token, retries=retries
        )
        return data

    async def _post_timed(
        self,
        context: ConnectorContext,
        endpoint: str,
        payload: dict[str, Any],
        *,
        user_token: str | None = None,
        retries: int | None = None,
    ) -> tuple[dict[str, Any], float]:
        config = self._config(context)
        url = f"{self._base_url(context)}/{endpoint.lstrip('/')}"
        if self._transport is None:
            await validate_outbound_url(
                url,
                allow_private=context.allow_private_networks,
                require_https=not context.allow_insecure_http,
            )
        body = dict(payload)
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Request-ID": context.correlation_id or str(uuid.uuid4()),
        }
        if user_token:
            body["userToken"] = user_token
        elif self._auth_method(context) == "access_token":
            token = self._access_token(context)
            if not token:
                raise CanaryApiError(
                    "Canary access-token authentication requires an access token.",
                    category="configuration",
                )
            headers["Authorization"] = f"Bearer {token}"

        attempts = config.max_retries if retries is None else max(0, retries)
        started = time.monotonic()
        for attempt in range(attempts + 1):
            try:
                async with build_http_client(
                    allow_private=context.allow_private_networks,
                    require_https=not context.allow_insecure_http,
                    timeout=config.timeout_seconds,
                    verify=self._verify(config),
                    transport=self._transport,
                ) as client:
                    response = await client.post(url, json=body, headers=headers)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt >= attempts:
                    raise CanaryApiError(
                        "The Canary Read API could not be reached.",
                        category="network",
                        permanent=False,
                    ) from exc
                await asyncio.sleep(config.retry_backoff_seconds * (2**attempt))
                continue

            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= attempts:
                    raise CanaryApiError(
                        f"The Canary Read API returned HTTP {response.status_code}.",
                        category="network",
                        status=f"HTTP {response.status_code}",
                        permanent=False,
                    )
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else config.retry_backoff_seconds
                except ValueError:
                    delay = config.retry_backoff_seconds
                await asyncio.sleep(min(max(delay, 0), 30) * (2**attempt))
                continue

            if response.status_code in {401, 403}:
                raise CanaryApiError(
                    "The Canary Read API rejected authentication.",
                    category="authentication",
                    status=f"HTTP {response.status_code}",
                )
            if response.status_code >= 400:
                raise CanaryApiError(
                    f"The Canary Read API returned HTTP {response.status_code}.",
                    category="request",
                    status=f"HTTP {response.status_code}",
                )
            try:
                data = response.json()
            except (ValueError, json.JSONDecodeError) as exc:
                raise CanaryApiError(
                    "The Canary Read API returned invalid JSON.", category="schema"
                ) from exc
            if not isinstance(data, dict):
                raise CanaryApiError(
                    "The Canary Read API returned an unexpected response shape.",
                    category="schema",
                )
            status = str(data.get("statusCode") or "")
            if status != "Good":
                errors = [str(item)[:300] for item in (data.get("errors") or [])][:10]
                if status in _LICENSE_STATUSES:
                    raise CanaryApiError(
                        "The Canary Views Service is not licensed for third-party read access.",
                        category="license",
                        status=status,
                        errors=errors,
                    )
                if status in _AUTH_STATUSES:
                    raise CanaryApiError(
                        "The Canary user token is missing or expired.",
                        category="authentication",
                        status=status,
                        errors=errors,
                    )
                raise CanaryApiError(
                    "The Canary Read API rejected the request.",
                    category="request",
                    status=status or "Errors",
                    errors=errors,
                )
            return data, (time.monotonic() - started) * 1000

        raise CanaryApiError(
            "The Canary Read API request failed after retries.",
            category="network",
            permanent=False,
        )

    async def _authenticated_post(
        self, context: ConnectorContext, endpoint: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        token = await self._user_token(context)
        try:
            return await self._post(context, endpoint, payload, user_token=token)
        except CanaryApiError as exc:
            if exc.category == "authentication" and token:
                self._clear_token(context)
                token = await self._user_token(context)
                return await self._post(context, endpoint, payload, user_token=token)
            raise

    # ------------------------------------------------------------------
    # Connection test and discovery
    # ------------------------------------------------------------------
    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        try:
            await self._authenticated_post(context, "browseNodes", {"path": ""})
            return AuthResult(
                authenticated=True,
                detail=(
                    f"Canary Read API reachable using {self._auth_method(context)} authentication."
                ),
            )
        except CanaryApiError as exc:
            return AuthResult(authenticated=False, detail=exc.message)

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.test_connection(context)
        return HealthResult(
            healthy=bool(result.get("authenticated") and result.get("views_reachable")),
            detail=str(result.get("detail") or ""),
        )

    async def test_connection(self, context: ConnectorContext) -> dict[str, Any]:
        report: dict[str, Any] = {
            "auth_method": self._auth_method(context),
            "endpoint": self._base_url(context),
            "authenticated": False,
            "views_reachable": False,
            "licensed": False,
            "latency_ms": None,
            "detail": None,
            "error_category": None,
        }
        try:
            await self._authenticated_post(context, "browseNodes", {"path": ""})
            report["authenticated"] = True
            data, latency = await self._post_timed(
                context,
                "getVirtualViews",
                {},
                user_token=await self._user_token(context),
            )
            report["views_reachable"] = True
            report["licensed"] = True
            report["latency_ms"] = round(latency, 2)
            report["views"] = [str(item) for item in (data.get("views") or [])][:50]
            report["detail"] = "Canary Read API reachable and licensed."
        except CanaryApiError as exc:
            report["detail"] = exc.message
            report["error_category"] = exc.category
        return report

    async def get_time_zones(self, context: ConnectorContext) -> list[str]:
        data = await self._authenticated_post(context, "getTimeZones", {})
        return [str(item) for item in (data.get("timeZones") or [])]

    async def get_views(self, context: ConnectorContext) -> list[str]:
        data = await self._authenticated_post(context, "getVirtualViews", {})
        return [str(item) for item in (data.get("views") or [])]

    async def browse_nodes(self, context: ConnectorContext, path: str = "") -> dict[str, Any]:
        data = await self._authenticated_post(context, "browseNodes", {"path": path})
        nodes = data.get("nodes") or {}
        return dict(nodes) if isinstance(nodes, dict) else {}

    async def browse_tags(
        self,
        context: ConnectorContext,
        *,
        path: str | None = None,
        deep: bool | None = None,
        search: str | None = None,
        limit: int | None = None,
        continuation: list[str] | None = None,
    ) -> tuple[list[str], list[str]]:
        config = self._config(context)
        payload: dict[str, Any] = {
            "path": config.path if path is None else path,
            "deep": config.deep if deep is None else deep,
            "search": config.search if search is None else search,
            "maxSize": min(limit or config.max_size, 10_000),
        }
        if continuation:
            payload["continuation"] = continuation
        data = await self._authenticated_post(context, "browseTags", payload)
        tags = [str(item) for item in (data.get("tags") or [])]
        return tags, continuation_of(data.get("continuation"))

    async def browse_all_tags(
        self,
        context: ConnectorContext,
        *,
        path: str | None = None,
        deep: bool | None = None,
        search: str | None = None,
        limit: int | None = None,
    ) -> tuple[list[str], list[str]]:
        config = self._config(context)
        target = limit or config.max_tags
        tags: list[str] = []
        next_continuation: list[str] = []
        for _ in range(config.max_batches):
            batch, next_continuation = await self.browse_tags(
                context,
                path=path,
                deep=deep,
                search=search,
                limit=min(config.max_size, target - len(tags)),
                continuation=next_continuation,
            )
            for tag in batch:
                if tag not in tags:
                    tags.append(tag)
            if not next_continuation or len(tags) >= target:
                break
        return tags[:target], next_continuation

    async def browse_status(self, context: ConnectorContext, views: list[str]) -> dict[str, Any]:
        data = await self._authenticated_post(context, "browseStatus", {"views": views})
        return dict(data.get("views") or {})

    async def get_tag_properties(
        self, context: ConnectorContext, tags: list[str]
    ) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        for start in range(0, len(tags), 500):
            data = await self._authenticated_post(
                context, "getTagProperties", {"tags": tags[start : start + 500]}
            )
            batch = data.get("properties") or {}
            if isinstance(batch, dict):
                properties.update(batch)
        return properties

    async def get_asset_types(
        self, context: ConnectorContext, *, view: str, parent_type: str = ""
    ) -> list[str]:
        data = await self._authenticated_post(
            context, "getAssetTypes", {"view": view, "parentType": parent_type}
        )
        return [str(item) for item in (data.get("assetTypes") or [])]

    async def get_asset_type_tags(
        self, context: ConnectorContext, *, view: str, asset_type: str, deep: bool = True
    ) -> list[str]:
        data = await self._authenticated_post(
            context,
            "getAssetTypeTags",
            {"view": view, "assetType": asset_type, "deep": deep},
        )
        return [str(item) for item in (data.get("assetTypeTags") or [])]

    async def get_asset_instances(
        self,
        context: ConnectorContext,
        *,
        view: str,
        asset_type: str,
        path: str = "",
        filter_expression: str = "",
    ) -> list[str]:
        data = await self._authenticated_post(
            context,
            "getAssetInstances",
            {
                "view": view,
                "assetType": asset_type,
                "path": path,
                "filterExpression": filter_expression,
            },
        )
        return [str(item) for item in (data.get("assetInstances") or [])]

    async def discover(
        self,
        context: ConnectorContext,
        *,
        view: str | None = None,
        asset_type: str | None = None,
        path: str | None = None,
    ) -> CanaryDiscoveryResult:
        config = self._config(context)
        views = await self.get_views(context)
        nodes = await self.browse_nodes(context, config.path if path is None else path)
        tags, next_continuation = await self.browse_all_tags(context, path=path)
        selected_view = view or config.view
        if selected_view and asset_type:
            for tag in await self.get_asset_type_tags(
                context, view=selected_view, asset_type=asset_type
            ):
                if tag not in tags:
                    tags.append(tag)
        return CanaryDiscoveryResult(
            views=views, nodes=nodes, tags=tags, continuation=next_continuation
        )

    # ------------------------------------------------------------------
    # Data retrieval
    # ------------------------------------------------------------------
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
        self, context: ConnectorContext, points: list[CanaryPoint]
    ) -> dict[int, str]:
        codes = sorted({point.quality_code for point in points if point.quality_code is not None})
        if not codes:
            return {}
        try:
            return await self.get_qualities(context, codes)
        except CanaryApiError:
            return {}

    async def get_tag_data(
        self,
        context: ConnectorContext,
        tags: list[str],
        *,
        start_time: str | None = None,
        end_time: str | None = None,
        aggregate_name: str | None = None,
        aggregate_interval: str | None = None,
        include_quality: bool | None = None,
        include_bounds: bool | None = None,
        max_size: int | None = None,
        continuation: list[str] | None = None,
        use_tag_data2: bool | None = None,
    ) -> CanaryTagDataBatch:
        if not tags:
            return CanaryTagDataBatch()
        config = self._config(context)
        payload: dict[str, Any] = {
            "tags": tags[:500],
            "includeQuality": config.include_quality
            if include_quality is None
            else include_quality,
            "maxSize": min(max_size or config.max_size, 100_000),
        }
        if start_time:
            payload["startTime"] = start_time
        if end_time:
            payload["endTime"] = end_time
        if aggregate_name and aggregate_interval:
            payload["aggregateName"] = aggregate_name
            payload["aggregateInterval"] = aggregate_interval
        if include_bounds is not None or config.include_bounds:
            payload["includeBounds"] = (
                config.include_bounds if include_bounds is None else include_bounds
            )
        if continuation:
            payload["continuation"] = continuation
        use_v2 = (
            config.use_tag_data2 or bool(aggregate_name) if use_tag_data2 is None else use_tag_data2
        )
        data = await self._authenticated_post(
            context, "getTagData2" if use_v2 else "getTagData", payload
        )
        raw_data = data.get("data") or {}
        parsed: dict[str, list[CanaryPoint]] = {}
        if isinstance(raw_data, dict):
            for tag, values in raw_data.items():
                parsed[str(tag)] = normalise_points(values)
        all_points = [point for points in parsed.values() for point in points]
        labels = await self._quality_labels(context, all_points)
        for points in parsed.values():
            for point in points:
                if point.quality_code is not None:
                    point.quality_description = labels.get(point.quality_code)
        return CanaryTagDataBatch(
            data=parsed, continuation=continuation_of(data.get("continuation"))
        )

    async def get_latest(self, context: ConnectorContext, tags: list[str]) -> CanaryTagDataBatch:
        end = datetime.now(UTC)
        start = end - timedelta(hours=1)
        return await self.get_tag_data(
            context,
            tags,
            start_time=start.isoformat(),
            end_time=end.isoformat(),
            include_quality=True,
        )

    async def get_live_data_token(
        self,
        context: ConnectorContext,
        tags: list[str],
        *,
        mode: str | None = None,
        include_quality: bool | None = None,
    ) -> str:
        config = self._config(context)
        data = await self._authenticated_post(
            context,
            "getLiveDataToken",
            {
                "tags": tags[:500],
                "mode": mode or config.live_mode,
                "includeQuality": (
                    config.include_quality if include_quality is None else include_quality
                ),
            },
        )
        token = data.get("liveDataToken")
        if not token:
            raise CanaryApiError("Canary did not return a live-data token.", category="live_token")
        return str(token)

    async def get_live_data(
        self,
        context: ConnectorContext,
        live_data_token: str,
        *,
        continuation: list[str] | None = None,
    ) -> CanaryLiveBatch:
        payload: dict[str, Any] = {"liveDataToken": live_data_token}
        if continuation:
            payload["continuation"] = continuation
        data = await self._authenticated_post(context, "getLiveData", payload)
        raw_data = data.get("data") or {}
        parsed: dict[str, list[CanaryPoint]] = {}
        if isinstance(raw_data, dict):
            for tag, values in raw_data.items():
                parsed[str(tag)] = normalise_points(values)
        all_points = [point for points in parsed.values() for point in points]
        labels = await self._quality_labels(context, all_points)
        for points in parsed.values():
            for point in points:
                if point.quality_code is not None:
                    point.quality_description = labels.get(point.quality_code)
        return CanaryLiveBatch(
            data=parsed,
            continuation=continuation_of(data.get("continuation")),
            live_data_token=live_data_token,
        )

    async def revoke_live_data_token(self, context: ConnectorContext, live_data_token: str) -> None:
        await self._authenticated_post(
            context, "revokeLiveDataToken", {"liveDataToken": live_data_token}
        )

    async def get_live_data_once(
        self,
        context: ConnectorContext,
        tags: list[str],
        *,
        mode: str | None = None,
        include_quality: bool | None = None,
    ) -> CanaryLiveBatch:
        token = await self.get_live_data_token(
            context, tags, mode=mode, include_quality=include_quality
        )
        try:
            return await self.get_live_data(context, token)
        finally:
            try:
                await self.revoke_live_data_token(context, token)
            except CanaryApiError:
                logger.info(
                    "canary_live_token_revoke_failed",
                    extra={"event": "canary_live_token_revoke_failed"},
                )

    async def get_events(
        self, context: ConnectorContext, payload: dict[str, Any]
    ) -> list[dict[str, Any]]:
        data = await self._authenticated_post(context, "getEvents", payload)
        return [dict(item) for item in (data.get("events") or []) if isinstance(item, dict)]

    async def get_adhoc_events(
        self, context: ConnectorContext, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._authenticated_post(context, "getAdhocEvents", payload)

    # ------------------------------------------------------------------
    # Common connector interface
    # ------------------------------------------------------------------
    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        tags = list(config.tags) or (await self.browse_all_tags(context))[0]
        if not tags:
            return FetchResult(records=[])
        continuation_point: list[str] | None = None
        if cursor:
            try:
                parsed_cursor = json.loads(cursor)
            except (TypeError, ValueError):
                parsed_cursor = None
            if isinstance(parsed_cursor, dict):
                continuation_point = continuation_of(parsed_cursor.get("continuation"))
            elif isinstance(parsed_cursor, list):
                continuation_point = continuation_of(parsed_cursor)
        batch = await self.get_tag_data(
            context,
            tags,
            start_time=config.start_time,
            end_time=config.end_time,
            aggregate_name=config.aggregate_name,
            aggregate_interval=config.aggregate_interval,
            include_quality=config.include_quality,
            continuation=continuation_point,
        )
        records: list[RawRecord] = []
        for tag, points in batch.data.items():
            if not points:
                continue
            latest = points[-1]
            records.append(
                RawRecord(
                    payload={
                        "tag": tag,
                        "site_id": config.site_id,
                        "view": config.view,
                        "asset_type": config.asset_type,
                        "asset_instance": config.asset_instance,
                        "values": [point.model_dump(mode="json") for point in points],
                        "quality_included": config.include_quality,
                        "aggregate_name": config.aggregate_name,
                        "aggregate_interval": config.aggregate_interval,
                        "simulated": False,
                    },
                    source="canary",
                    source_record_id=f"{tag}:{latest.timestamp_text}",
                    event_type="canary.tag_data",
                    occurred_at=latest.timestamp,
                )
            )
        next_cursor = (
            json.dumps({"continuation": batch.continuation}, separators=(",", ":"))
            if batch.continuation
            else None
        )
        return FetchResult(records=records, cursor=next_cursor)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = self._config(context)
        tag = str(raw.payload.get("tag") or "unknown")
        values = raw.payload.get("values") or []
        latest = values[-1] if values else None
        detail = f"{len(values)} reading(s) from {config.site_id or config.view or 'historian'}"
        if latest:
            detail += f"; latest source timestamp {latest.get('timestamp_text')}"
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
                "view": config.view,
                "asset_type": config.asset_type,
                "asset_instance": config.asset_instance,
                "values": values,
                "latest": latest,
                "quality_included": config.include_quality,
                "aggregate_name": config.aggregate_name,
                "aggregate_interval": config.aggregate_interval,
                "simulated": False,
            },
        )


def continuation_of(value: Any) -> list[str]:
    return continuation(value)


def quality_category(code: int | None, description: str | None) -> str:
    return normalize_quality(code, description)
