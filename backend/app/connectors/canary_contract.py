"""Canary Read API data contracts and parsing helpers."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import BadRequestError

_TIMESTAMP_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})[T ](?P<time>\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<fraction>\d+))?(?P<zone>Z|[+-]\d{1,2}:?\d{2})?$"
)


class CanaryApiError(BadRequestError):
    """Structured Canary error that never contains credentials."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "api",
        status: str = "Errors",
        errors: list[str] | None = None,
        permanent: bool = True,
    ) -> None:
        super().__init__(
            message,
            code="canary_api_error",
            details={
                "category": category,
                "status": status,
                "errors": (errors or [])[:10],
                "permanent": permanent,
            },
        )
        self.category = category
        self.status = status
        self.errors = (errors or [])[:10]
        self.permanent = permanent


class CanaryPoint(BaseModel):
    timestamp: datetime
    timestamp_text: str
    value: Any = None
    quality_code: int | None = None
    quality_description: str | None = None


class CanaryTagData(BaseModel):
    tag: str
    points: list[CanaryPoint] = Field(default_factory=list)


class CanaryTagDataBatch(BaseModel):
    data: dict[str, list[CanaryPoint]] = Field(default_factory=dict)
    continuation: list[str] = Field(default_factory=list)


class CanaryLiveBatch(CanaryTagDataBatch):
    live_data_token: str


class CanaryDiscoveryResult(BaseModel):
    views: list[str] = Field(default_factory=list)
    nodes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    continuation: list[str] = Field(default_factory=list)


def _normalise_zone(zone: str | None) -> str:
    if not zone or zone == "Z":
        return "+00:00"
    sign, value = zone[0], zone[1:]
    if ":" not in value:
        value = f"{value[: len(value) - 2]}:{value[-2:]}"
    head, tail = value.split(":", 1)
    return f"{sign}{int(head):02d}:{tail}"


def parse_canary_timestamp(value: Any) -> tuple[datetime, str]:
    """Parse a documented Canary timestamp and preserve its source text."""
    if isinstance(value, datetime):
        parsed = value if value.tzinfo else value.replace(tzinfo=UTC)
        return parsed.astimezone(UTC).replace(tzinfo=None), value.isoformat()
    text = str(value or "").strip()
    match = _TIMESTAMP_RE.match(text)
    if match:
        fraction = (match.group("fraction") or "")[:6]
        normalised = (
            f"{match.group('date')}T{match.group('time')}"
            f"{'.' + fraction if fraction else ''}{_normalise_zone(match.group('zone'))}"
        )
        try:
            parsed = datetime.fromisoformat(normalised)
            return parsed.astimezone(UTC).replace(tzinfo=None), text
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CanaryApiError(
            "The Canary response contained an invalid timestamp.",
            category="schema",
            permanent=True,
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).replace(tzinfo=None), text


def quality_code(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def point_from_item(item: Any) -> CanaryPoint | None:
    if isinstance(item, (list, tuple)):
        if not item:
            return None
        timestamp, timestamp_text = parse_canary_timestamp(item[0])
        return CanaryPoint(
            timestamp=timestamp,
            timestamp_text=timestamp_text,
            value=item[1] if len(item) > 1 else None,
            quality_code=quality_code(item[2]) if len(item) > 2 else None,
        )
    if isinstance(item, dict):
        raw_timestamp = item.get("t") or item.get("time") or item.get("timestamp")
        if raw_timestamp is None:
            return None
        timestamp, timestamp_text = parse_canary_timestamp(raw_timestamp)
        raw_quality = item.get("q") if "q" in item else item.get("quality")
        return CanaryPoint(
            timestamp=timestamp,
            timestamp_text=timestamp_text,
            value=item.get("v") if "v" in item else item.get("value"),
            quality_code=quality_code(raw_quality),
        )
    return None


def normalise_points(values: Any) -> list[CanaryPoint]:
    if not isinstance(values, list):
        return []
    points = [point for item in values if (point := point_from_item(item)) is not None]
    points.sort(key=lambda point: point.timestamp)
    return points


def normalize_quality(code: int | None, description: str | None) -> str:
    """Map a Canary quality without hiding unknown codes."""
    if code is None:
        return "UNKNOWN"
    label = (description or "").strip().lower()
    if label in {"good", "ok", "normal"}:
        return "GOOD"
    if "no data" in label or "missing" in label or "not connected" in label:
        return "MISSING"
    if any(word in label for word in ("bad", "fail", "error", "out of range", "off spec")):
        return "BAD"
    if any(word in label for word in ("uncertain", "questionable", "partial", "degraded")):
        return "UNCERTAIN"
    return "UNKNOWN"


def continuation(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [value]
    return []
