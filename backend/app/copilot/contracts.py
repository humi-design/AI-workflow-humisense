"""Normalized Copilot contracts shared by services and the API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class TimeRange:
    start: datetime
    end: datetime
    label: str
    kind: str = "relative"

    def as_dict(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "label": self.label,
            "type": self.kind,
        }


@dataclass(slots=True)
class Intent:
    intent: str
    question: str
    time_range: TimeRange
    asset_id: str | None = None
    asset_code: str | None = None
    asset_name: str | None = None
    production_line_id: str | None = None
    production_line_code: str | None = None
    tag_id: str | None = None
    tag_key: str | None = None
    requested_analysis: list[str] = field(default_factory=list)
    evidence_sources: list[str] = field(default_factory=list)
    desired_output: str = "investigation"
    action_requested: bool = False
    requested_action_type: str | None = None
    clarification_question: str | None = None
    confidence: str = "medium"
    limitations: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "question": self.question,
            "asset_id": self.asset_id,
            "asset_code": self.asset_code,
            "asset_name": self.asset_name,
            "production_line_id": self.production_line_id,
            "production_line_code": self.production_line_code,
            "tag_id": self.tag_id,
            "tag_key": self.tag_key,
            "time_range": self.time_range.as_dict(),
            "requested_analysis": self.requested_analysis,
            "evidence_sources": self.evidence_sources,
            "desired_output": self.desired_output,
            "action_requested": self.action_requested,
            "requested_action_type": self.requested_action_type,
            "clarification_question": self.clarification_question,
            "confidence": self.confidence,
            "limitations": self.limitations,
        }


@dataclass(slots=True)
class Evidence:
    evidence_id: str
    source_type: str
    source_id: str | None
    evidence_category: str
    retrieval_timestamp: datetime
    asset_id: str | None = None
    tag_id: str | None = None
    timestamp: datetime | None = None
    observed_value: float | None = None
    observed_text: str | None = None
    unit: str | None = None
    quality: str | None = None
    provenance: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)
    synthetic: bool = False
    limitations: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "evidence_category": self.evidence_category,
            "retrieval_timestamp": self.retrieval_timestamp.isoformat(),
            "asset_id": self.asset_id,
            "tag_id": self.tag_id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "observed_value": self.observed_value,
            "observed_text": self.observed_text,
            "unit": self.unit,
            "quality": self.quality,
            "provenance": self.provenance,
            "details": self.details,
            "synthetic": self.synthetic,
            "limitations": self.limitations,
        }


@dataclass(slots=True)
class EvidenceBundle:
    source: str
    status: str
    items: list[Evidence] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "status": self.status,
            "items": [item.as_dict() for item in self.items],
            "limitations": self.limitations,
            "detail": self.detail,
        }


@dataclass(slots=True)
class ReasoningOutput:
    summary: str
    analysis: str
    hypotheses: list[dict[str, Any]] = field(default_factory=list)
    recommended_checks: list[dict[str, Any]] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    suggested_action: dict[str, Any] | None = None
    provider: str | None = None
    model: str | None = None
    used_llm: bool = False


@dataclass(slots=True)
class InvestigationResult:
    investigation_id: str
    organization_id: str
    user_id: str
    asset_id: str | None
    question: str
    intent: Intent
    status: str
    summary: str
    observed_facts: list[dict[str, Any]]
    calculations: dict[str, Any]
    ml_findings: list[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    unknowns: list[str]
    limitations: list[str]
    recommended_checks: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    suggested_action: dict[str, Any] | None
    confidence: str
    synthetic: bool
    provider: str | None
    model: str | None
    created_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.investigation_id,
            "organization_id": self.organization_id,
            "user_id": self.user_id,
            "asset_id": self.asset_id,
            "question": self.question,
            "intent": self.intent.as_dict(),
            "status": self.status,
            "summary": self.summary,
            "observed_facts": self.observed_facts,
            "calculations": self.calculations,
            "ml_findings": self.ml_findings,
            "hypotheses": self.hypotheses,
            "unknowns": self.unknowns,
            "limitations": self.limitations,
            "recommended_checks": self.recommended_checks,
            "recommendations": self.recommendations,
            "evidence": self.evidence,
            "sources": self.sources,
            "suggested_action": self.suggested_action,
            "confidence": self.confidence,
            "synthetic": self.synthetic,
            "model_provider": self.provider,
            "model_name": self.model,
            "created_at": self.created_at.isoformat(),
        }
