"""Development-only Canary simulator.

It implements the same adapter interface as the real Canary connector and feeds
the same normalization and ingestion pipeline. Every record is labelled
SIMULATED. Production deployments refuse to create this connector type.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from app.connectors.base import (
    AuthResult,
    ConnectorCapability,
    ConnectorContext,
    HealthResult,
    NormalizedRecord,
    RawRecord,
)
from app.connectors.canary_connector import (
    CanaryApiError,
    CanaryConnector,
    CanaryLiveBatch,
    CanaryPoint,
    CanaryTagDataBatch,
)
from app.connectors.config import CanarySimulatedConnectorConfig
from app.models.enums import ConnectorType

_TAGS: tuple[dict[str, Any], ...] = (
    {
        "tag": "HumisenseDemo.Assembly.CNC-01.Temperature",
        "name": "CNC-01 spindle temperature",
        "unit": "degC",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-01",
        "base": 68.0,
        "spread": 2.4,
    },
    {
        "tag": "HumisenseDemo.Assembly.CNC-01.Vibration",
        "name": "CNC-01 vibration",
        "unit": "mm/s",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-01",
        "base": 2.1,
        "spread": 0.4,
    },
    {
        "tag": "HumisenseDemo.Assembly.CNC-01.MotorCurrent",
        "name": "CNC-01 motor current",
        "unit": "A",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-01",
        "base": 14.2,
        "spread": 1.1,
    },
    {
        "tag": "HumisenseDemo.Assembly.CNC-02.Temperature",
        "name": "CNC-02 spindle temperature",
        "unit": "degC",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-02",
        "base": 66.0,
        "spread": 2.0,
    },
    {
        "tag": "HumisenseDemo.Assembly.CNC-02.Vibration",
        "name": "CNC-02 vibration",
        "unit": "mm/s",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-02",
        "base": 1.9,
        "spread": 0.35,
    },
    {
        "tag": "HumisenseDemo.Assembly.CNC-02.ProductionCount",
        "name": "CNC-02 production count",
        "unit": "units",
        "data_type": "numeric",
        "asset_type": "CNC",
        "asset_instance": "Assembly.CNC-02",
        "base": 1240.0,
        "spread": 0.0,
    },
    {
        "tag": "HumisenseDemo.PressShop.Press-02.Pressure",
        "name": "Hydraulic press 02 pressure",
        "unit": "bar",
        "data_type": "numeric",
        "asset_type": "Press",
        "asset_instance": "PressShop.Press-02",
        "base": 182.0,
        "spread": 6.0,
    },
    {
        "tag": "HumisenseDemo.PressShop.Press-02.State",
        "name": "Hydraulic press 02 state",
        "unit": None,
        "data_type": "string",
        "asset_type": "Press",
        "asset_instance": "PressShop.Press-02",
        "base": 1.0,
        "spread": 0.0,
    },
    {
        "tag": "HumisenseDemo.Utilities.Pump-01.Pressure",
        "name": "Coolant pump 01 pressure",
        "unit": "bar",
        "data_type": "numeric",
        "asset_type": "Pump",
        "asset_instance": "Utilities.Pump-01",
        "base": 4.4,
        "spread": 0.2,
    },
    {
        "tag": "HumisenseDemo.Utilities.Compressor-01.Pressure",
        "name": "Compressor 01 discharge pressure",
        "unit": "bar",
        "data_type": "numeric",
        "asset_type": "Compressor",
        "asset_instance": "Utilities.Compressor-01",
        "base": 7.8,
        "spread": 0.35,
    },
    {
        "tag": "HumisenseDemo.Utilities.Compressor-01.Temperature",
        "name": "Compressor 01 discharge temperature",
        "unit": "degC",
        "data_type": "numeric",
        "asset_type": "Compressor",
        "asset_instance": "Utilities.Compressor-01",
        "base": 81.0,
        "spread": 3.5,
    },
    {
        "tag": "HumisenseDemo.Utilities.Motor-01.Vibration",
        "name": "Motor 01 vibration",
        "unit": "mm/s",
        "data_type": "numeric",
        "asset_type": "Motor",
        "asset_instance": "Utilities.Motor-01",
        "base": 2.8,
        "spread": 0.6,
    },
    {
        "tag": "HumisenseDemo.Utilities.Motor-01.DowntimeMinutes",
        "name": "Motor 01 downtime",
        "unit": "minutes",
        "data_type": "numeric",
        "asset_type": "Motor",
        "asset_instance": "Utilities.Motor-01",
        "base": 0.0,
        "spread": 0.0,
    },
)

_QUALITIES = {192: "Good", 32768: "No Data", 0: "Bad", 64: "Uncertain"}


def _stable_random(seed: int, tag: str, index: int) -> float:
    digest = hashlib.sha256(f"{seed}:{tag}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _iso(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


class CanarySimulatedConnector(CanaryConnector):
    key = "canary_simulated"
    connector_type = ConnectorType.CANARY
    display_name = "Canary Labs (Simulated)"
    description = (
        "Development-only Canary Views API simulator. It uses the same connector "
        "interface and ingestion pipeline and labels every reading SIMULATED."
    )
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ()
    supports_polling = True
    config_model = CanarySimulatedConnectorConfig
    status_note = (
        "Local simulation only. It is not a Canary historian and its values must "
        "never be presented as real historian data."
    )

    def __init__(self, *, transport=None) -> None:
        super().__init__(transport=transport)
        self._live_tokens: dict[str, dict[str, Any]] = {}

    def _config(self, context: ConnectorContext) -> CanarySimulatedConnectorConfig:
        return CanarySimulatedConnectorConfig.model_validate(context.config)

    def _sim_config(self, context: ConnectorContext) -> CanarySimulatedConnectorConfig:
        return self._config(context)

    def _selected_tags(self, context: ConnectorContext) -> list[str]:
        config = self._sim_config(context)
        known = {item["tag"] for item in _TAGS}
        if config.tags:
            return [tag for tag in config.tags if tag in known] or [item["tag"] for item in _TAGS]
        return [item["tag"] for item in _TAGS]

    def _tag_meta(self, tag: str) -> dict[str, Any]:
        for item in _TAGS:
            if item["tag"] == tag:
                return item
        return {
            "tag": tag,
            "name": tag.rsplit(".", 1)[-1],
            "unit": None,
            "data_type": "numeric",
            "asset_type": "Unknown",
            "asset_instance": "",
            "base": 1.0,
            "spread": 0.1,
        }

    def _generate(
        self, context: ConnectorContext, tag: str, start: datetime, end: datetime
    ) -> list[CanaryPoint]:
        config = self._sim_config(context)
        meta = self._tag_meta(tag)
        scenario = config.scenario
        interval = max(5, config.sample_interval_seconds)
        points: list[CanaryPoint] = []
        index = 0
        cursor = start.replace(second=0, microsecond=0)
        total_steps = max(1, int((end - start).total_seconds()) // interval)
        while cursor <= end:
            if scenario == "missing" and tag.endswith(("Pressure", "Vibration")) and index % 3 == 0:
                cursor += timedelta(seconds=interval)
                index += 1
                continue
            rng = _stable_random(config.seed, tag, index)
            noise = (rng - 0.5) * 2 * float(meta["spread"])
            trend = 0.0
            if scenario in {"drift", "mixed"}:
                progress = min(1.0, max(0.0, index / total_steps))
                trend = progress * max(1.0, float(meta["spread"]) * 4)
            value: Any = round(float(meta["base"]) + noise + trend, 4)
            if meta["data_type"] == "string":
                value = "running" if int(rng * 10) % 4 else "idle"
            quality = 192
            if scenario in {"poor_quality", "mixed"} and index % 11 == 0:
                quality = 0
            if (
                scenario in {"outlier", "mixed"}
                and index == total_steps // 2
                and meta["data_type"] == "numeric"
            ):
                value = round(float(value) * 2.4, 4)
            if scenario == "missing" and index % 13 == 0:
                quality = 32768
                value = None
            points.append(
                CanaryPoint(
                    timestamp=cursor,
                    timestamp_text=_iso(cursor),
                    value=value,
                    quality_code=quality,
                    quality_description=_QUALITIES.get(quality),
                )
            )
            cursor += timedelta(seconds=interval)
            index += 1
        return points

    def _latest_point(self, context: ConnectorContext, tag: str) -> CanaryPoint:
        config = self._sim_config(context)
        now = datetime.now(UTC).replace(tzinfo=None, second=0, microsecond=0)
        meta = self._tag_meta(tag)
        if config.scenario == "missing" and tag.endswith(("Pressure", "Vibration")):
            now -= timedelta(hours=2)
        elif config.scenario in {"mixed", "poor_quality"} and tag.endswith("Vibration"):
            now -= timedelta(minutes=7)
        rng = _stable_random(config.seed, tag, int(now.timestamp() // 60))
        value: Any = round(float(meta["base"]) + (rng - 0.5) * 2 * float(meta["spread"]), 4)
        if meta["data_type"] == "string":
            value = "running" if rng > 0.3 else "idle"
        quality = 192
        if config.scenario in {"poor_quality", "mixed"} and tag.endswith("Temperature"):
            quality = 64
        if config.scenario == "outlier" and tag.endswith("Vibration"):
            value = round(float(value) * 2.6, 4)
        return CanaryPoint(
            timestamp=now,
            timestamp_text=_iso(now),
            value=value,
            quality_code=quality,
            quality_description=_QUALITIES.get(quality),
        )

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        return AuthResult(authenticated=True, detail="Simulated Canary Views API is available.")

    async def health(self, context: ConnectorContext) -> HealthResult:
        return HealthResult(healthy=True, detail="Simulated Canary Views API is available.")

    async def test_connection(self, context: ConnectorContext) -> dict[str, Any]:
        return {
            "auth_method": "simulated",
            "endpoint": "simulated://canary",
            "authenticated": True,
            "views_reachable": True,
            "licensed": True,
            "latency_ms": 0.0,
            "views": ["Humisense Demo Plant"],
            "detail": "Simulated Canary connection. No historian was contacted.",
            "error_category": None,
            "simulated": True,
        }

    async def get_time_zones(self, context: ConnectorContext) -> list[str]:
        return ["UTC"]

    async def get_views(self, context: ConnectorContext) -> list[str]:
        return ["Humisense Demo Plant"]

    async def browse_nodes(self, context: ConnectorContext, path: str = "") -> dict[str, Any]:
        nodes = {
            "Assembly": {"fullPath": "HumisenseDemo.Assembly", "hasNodes": True, "hasTags": True},
            "PressShop": {"fullPath": "HumisenseDemo.PressShop", "hasNodes": True, "hasTags": True},
            "Utilities": {"fullPath": "HumisenseDemo.Utilities", "hasNodes": True, "hasTags": True},
        }
        if path:
            prefix = path.rstrip(".")
            return {
                key: value for key, value in nodes.items() if value["fullPath"].startswith(prefix)
            }
        return nodes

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
        config = self._sim_config(context)
        tags = self._selected_tags(context)
        prefix = (path or config.path or "").strip(".")
        if prefix:
            tags = [tag for tag in tags if tag.startswith(prefix)]
        search_text = (search or config.search or "").strip().lower()
        if search_text:
            terms = search_text.split()
            tags = [tag for tag in tags if all(term in tag.lower() for term in terms)]
        return tags[: limit or config.max_tags], []

    async def browse_all_tags(
        self,
        context: ConnectorContext,
        *,
        path: str | None = None,
        deep: bool | None = None,
        search: str | None = None,
        limit: int | None = None,
    ) -> tuple[list[str], list[str]]:
        return await self.browse_tags(context, path=path, deep=deep, search=search, limit=limit)

    async def browse_status(self, context: ConnectorContext, views: list[str]) -> dict[str, Any]:
        return {view: {"sequence": "0"} for view in views}

    async def get_tag_properties(
        self, context: ConnectorContext, tags: list[str]
    ) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for tag in tags:
            meta = self._tag_meta(tag)
            result[tag] = {
                "description": meta["name"],
                "units": meta["unit"],
                "dataType": meta["data_type"],
                "assetType": meta["asset_type"],
                "assetInstance": meta["asset_instance"],
                "simulated": True,
            }
        return result

    async def get_asset_types(
        self, context: ConnectorContext, *, view: str, parent_type: str = ""
    ) -> list[str]:
        return ["CNC", "Press", "Pump", "Compressor", "Motor"]

    async def get_asset_type_tags(
        self, context: ConnectorContext, *, view: str, asset_type: str, deep: bool = True
    ) -> list[str]:
        return [item["tag"] for item in _TAGS if item["asset_type"] == asset_type]

    async def get_asset_instances(
        self,
        context: ConnectorContext,
        *,
        view: str,
        asset_type: str,
        path: str = "",
        filter_expression: str = "",
    ) -> list[str]:
        return sorted(
            {item["asset_instance"] for item in _TAGS if item["asset_type"] == asset_type}
        )

    async def get_aggregates(self, context: ConnectorContext) -> dict[str, str]:
        return {
            "TimeAverage2": "Time-weighted average over the interval",
            "Minimum2": "Minimum value over the interval",
            "Maximum2": "Maximum value over the interval",
        }

    async def get_qualities(self, context: ConnectorContext, codes: list[int]) -> dict[int, str]:
        return {code: _QUALITIES.get(code, "Unknown") for code in codes}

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
        config = self._sim_config(context)
        selected = [tag for tag in tags if tag in {item["tag"] for item in _TAGS}]
        limit = min(max_size or config.max_size, 10_000)
        if not start_time and not end_time:
            return CanaryTagDataBatch(
                data={tag: [self._latest_point(context, tag)] for tag in selected}
            )
        end = _parse_sim_time(end_time) or datetime.now(UTC).replace(tzinfo=None)
        start = _parse_sim_time(start_time) or (end - timedelta(hours=config.history_hours))
        if start > end:
            start, end = end, start
        data: dict[str, list[CanaryPoint]] = {}
        for tag in selected:
            points = self._generate(context, tag, start, end)[-limit:]
            if aggregate_name and aggregate_interval:
                points = _aggregate(points, aggregate_interval)
            data[tag] = points
        return CanaryTagDataBatch(data=data)

    async def get_latest(self, context: ConnectorContext, tags: list[str]) -> CanaryTagDataBatch:
        return await self.get_tag_data(context, tags, include_quality=True)

    async def get_live_data_token(
        self,
        context: ConnectorContext,
        tags: list[str],
        *,
        mode: str | None = None,
        include_quality: bool | None = None,
    ) -> str:
        token = f"sim-live-{secrets.token_urlsafe(16)}"
        now = datetime.now(UTC).replace(tzinfo=None)
        self._live_tokens[token] = {
            "tags": tags,
            "mode": mode or self._sim_config(context).live_mode,
            "created": now,
            "last_seen": now,
        }
        return token

    async def get_live_data(
        self,
        context: ConnectorContext,
        live_data_token: str,
        *,
        continuation: list[str] | None = None,
    ) -> CanaryLiveBatch:
        session = self._live_tokens.get(live_data_token)
        now = datetime.now(UTC).replace(tzinfo=None)
        if session is None or now - session["last_seen"] > timedelta(minutes=5):
            self._live_tokens.pop(live_data_token, None)
            raise CanaryApiError(
                "The simulated live-data token is missing or expired.", category="live_token"
            )
        session["last_seen"] = now
        data = {
            tag: [self._latest_point(context, tag)]
            for tag in session["tags"]
            if tag in {item["tag"] for item in _TAGS}
        }
        return CanaryLiveBatch(data=data, live_data_token=live_data_token)

    async def revoke_live_data_token(self, context: ConnectorContext, live_data_token: str) -> None:
        self._live_tokens.pop(live_data_token, None)

    async def get_events(
        self, context: ConnectorContext, payload: dict[str, Any]
    ) -> list[dict[str, Any]]:
        return []

    async def get_adhoc_events(
        self, context: ConnectorContext, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return {"events": [], "continuation": None, "simulated": True}

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        normalized = super().normalize(context, raw)
        normalized.source = "canary-simulated"
        normalized.payload["simulated"] = True
        normalized.payload["data_origin"] = "SIMULATED"
        normalized.description = f"SIMULATED. {normalized.description}"
        return normalized


def _parse_sim_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed


def _interval_seconds(value: str) -> int:
    text = value.strip().lower()
    if text.endswith("s"):
        return max(5, int(float(text[:-1])))
    if text.endswith("m"):
        return max(5, int(float(text[:-1]) * 60))
    if text.endswith("h"):
        return max(5, int(float(text[:-1]) * 3600))
    try:
        numbers = [int(part) for part in text.split(":")]
    except ValueError:
        return 3600
    while len(numbers) < 3:
        numbers.insert(0, 0)
    return max(5, numbers[0] * 3600 + numbers[1] * 60 + numbers[2])


def _aggregate(points: list[CanaryPoint], interval: str) -> list[CanaryPoint]:
    seconds = _interval_seconds(interval)
    buckets: dict[datetime, list[CanaryPoint]] = {}
    for point in points:
        epoch = int(point.timestamp.timestamp())
        bucket = datetime.fromtimestamp(epoch - epoch % seconds, tz=UTC).replace(tzinfo=None)
        buckets.setdefault(bucket, []).append(point)
    result: list[CanaryPoint] = []
    for bucket, items in sorted(buckets.items()):
        numeric = [float(item.value) for item in items if isinstance(item.value, (int, float))]
        value = round(sum(numeric) / len(numeric), 4) if numeric else items[-1].value
        result.append(
            CanaryPoint(
                timestamp=bucket,
                timestamp_text=_iso(bucket),
                value=value,
                quality_code=items[-1].quality_code,
                quality_description=items[-1].quality_description,
            )
        )
    return result
