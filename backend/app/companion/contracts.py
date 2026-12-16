"""Shared Layer 10 context and citation contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def json_safe(value: Any) -> Any:
    """Convert datetimes and other leaf values into JSON-safe primitives."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass(slots=True)
class ContextReference:
    type: str
    id: str
    label: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"type": self.type, "id": self.id, "label": self.label}


@dataclass(slots=True)
class ContextItem:
    citation_id: str
    source_type: str
    source_id: str | None
    title: str
    excerpt: str
    metadata: dict[str, Any] = field(default_factory=dict)
    synthetic: bool = False
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC).replace(tzinfo=None))

    def as_dict(self) -> dict[str, Any]:
        return {
            "citation_id": self.citation_id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "title": self.title,
            "excerpt": self.excerpt,
            "metadata": json_safe(self.metadata),
            "synthetic": self.synthetic,
            "retrieved_at": self.retrieved_at.isoformat(),
        }


@dataclass(slots=True)
class ContextSection:
    name: str
    status: str
    count: int = 0
    detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "count": self.count,
            "detail": self.detail,
        }


@dataclass(slots=True)
class ContextAssembly:
    employee: dict[str, Any]
    permissions: list[str]
    context_refs: list[ContextReference]
    items: list[ContextItem] = field(default_factory=list)
    sections: list[ContextSection] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    prompt_text: str = ""
    total_chars: int = 0

    @property
    def citations(self) -> list[dict[str, Any]]:
        return [item.as_dict() for item in self.items]

    def as_dict(self) -> dict[str, Any]:
        return {
            "employee": json_safe(self.employee),
            "permissions": self.permissions,
            "context_refs": [item.as_dict() for item in self.context_refs],
            "items": self.citations,
            "citations": self.citations,
            "sections": [section.as_dict() for section in self.sections],
            "warnings": self.warnings,
            "total_chars": self.total_chars,
        }
