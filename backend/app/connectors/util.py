"""Small normalization helpers shared by connectors."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.models.enums import WorkItemPriority


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def text(value: Any, *, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def parse_datetime(value: Any, *, default: datetime | None = None) -> datetime:
    if value is None or value == "":
        return default or utcnow()
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        parsed = datetime.fromtimestamp(float(value), tz=UTC)
    else:
        raw = str(value).strip()
        if not raw:
            return default or utcnow()
        if raw.endswith("Z"):
            raw = f"{raw[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp: {value!r}") from exc
    if parsed.tzinfo is not None:
        return parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def parse_priority(
    value: Any, *, default: WorkItemPriority = WorkItemPriority.NORMAL
) -> WorkItemPriority:
    if isinstance(value, WorkItemPriority):
        return value
    if value is None:
        return default
    normalized = text(value).lower().replace(" ", "_")
    aliases = {
        "medium": WorkItemPriority.NORMAL,
        "moderate": WorkItemPriority.NORMAL,
        "critical": WorkItemPriority.URGENT,
        "p1": WorkItemPriority.URGENT,
        "p2": WorkItemPriority.HIGH,
        "p3": WorkItemPriority.NORMAL,
        "p4": WorkItemPriority.LOW,
    }
    if normalized in aliases:
        return aliases[normalized]
    try:
        return WorkItemPriority(normalized)
    except ValueError:
        return default
