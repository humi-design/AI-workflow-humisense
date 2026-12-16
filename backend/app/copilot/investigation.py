"""Investigation orchestration for the Industrial Copilot."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.analysis import (
    compare_production_summaries,
    compare_sensor_summaries,
    production_summary,
    sensor_summary,
    series_correlations,
)
from app.copilot.contracts import (
    Evidence,
    Intent,
    InvestigationResult,
    ReasoningOutput,
)
from app.copilot.evidence import EvidenceRetriever
from app.copilot.intent import IntentEngine
from app.copilot.reasoning import CopilotReasoner
from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.ml.adapter import IndustrialDataAdapter
from app.models.collaboration import Conversation
from app.models.copilot import CopilotEvidence, CopilotInvestigation, CopilotRecommendation
from app.repositories.copilot import (
    CopilotEvidenceRepository,
    CopilotInvestigationRepository,
    CopilotRecommendationRepository,
)
from app.services.operations import AuditService
from app.services.permissions import COPILOT_USE

logger = logging.getLogger(__name__)


class CopilotInvestigationService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.intents = IntentEngine(session, settings)
        self.investigations = CopilotInvestigationRepository(session)
        self.evidence = CopilotEvidenceRepository(session)
        self.recommendations = CopilotRecommendationRepository(session)
        self.audit = AuditService(session)
        self.adapter = IndustrialDataAdapter(session, settings)
        self.reasoner = CopilotReasoner(session, settings)

    async def investigate(
        self,
        *,
        organization_id: str,
        user_id: str,
        question: str,
        permissions: tuple[str, ...],
        conversation: Conversation | None = None,
        asset_id: str | None = None,
        production_line_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        message_id: str | None = None,
        request_id: str | None = None,
    ) -> InvestigationResult:
        if not self.settings.copilot_enabled:
            raise ServiceUnavailableError("The Industrial Copilot is disabled.")
        context = dict(conversation.metadata_json or {}) if conversation else {}
        intent = await self.intents.interpret(
            organization_id=organization_id,
            question=question,
            context=context,
            asset_id=asset_id,
            production_line_id=production_line_id,
            start=start,
            end=end,
        )
        if intent.clarification_question and not intent.asset_id and not intent.production_line_id:
            result = await self._persist_clarification(
                organization_id=organization_id,
                user_id=user_id,
                question=question,
                intent=intent,
                conversation=conversation,
                message_id=message_id,
            )
            await self._audit(
                organization_id=organization_id,
                user_id=user_id,
                action="copilot.investigation.needs_clarification",
                entity_id=result.investigation_id,
                request_id=request_id,
                metadata={"intent": intent.intent},
            )
            return result

        retriever = EvidenceRetriever(
            self.session,
            self.settings,
            principal_permissions=permissions,
            user_id=user_id,
        )
        bundles = await retriever.retrieve(
            organization_id=organization_id,
            intent=intent,
        )
        evidence = [item for bundle in bundles for item in bundle.items]
        missing = [
            f"{bundle.source}: {bundle.detail or bundle.status}"
            for bundle in bundles
            if bundle.status != "ok"
        ]
        facts, calculations, ml_findings = self._facts_and_calculations(evidence, intent)
        if (
            intent.intent == "historical_comparison"
            or "historical_comparison" in intent.requested_analysis
        ):
            comparison = await self._historical_comparison(organization_id, intent)
            if comparison:
                calculations["historical_comparison"] = comparison
        reasoning = await self.reasoner.reason(
            organization_id=organization_id,
            user_id=user_id,
            question=question,
            intent=intent,
            evidence=evidence,
            facts=facts,
            calculations=calculations,
            missing=missing,
        )
        if intent.action_requested and not reasoning.suggested_action:
            reasoning.suggested_action = self._suggested_action(intent, evidence)
        sources = [bundle.as_dict() | {"item_count": len(bundle.items)} for bundle in bundles]
        synthetic = any(item.synthetic for item in evidence)
        confidence = self._confidence(evidence, ml_findings)
        investigation = await self._persist(
            organization_id=organization_id,
            user_id=user_id,
            question=question,
            intent=intent,
            conversation=conversation,
            message_id=message_id,
            status="completed",
            facts=facts,
            calculations=calculations,
            ml_findings=ml_findings,
            reasoning=reasoning,
            sources=sources,
            synthetic=synthetic,
            confidence=confidence,
        )
        await self._persist_evidence(
            organization_id=organization_id,
            investigation_id=investigation.id,
            evidence=evidence,
        )
        recommendations = await self._persist_recommendations(
            organization_id=organization_id,
            investigation_id=investigation.id,
            reasoning=reasoning,
        )
        if conversation is not None:
            metadata = dict(conversation.metadata_json or {})
            metadata.update(
                {
                    "asset_id": intent.asset_id or metadata.get("asset_id"),
                    "production_line_id": intent.production_line_id
                    or metadata.get("production_line_id"),
                    "last_investigation_id": investigation.id,
                    "last_time_start": intent.time_range.start.isoformat(),
                    "last_time_end": intent.time_range.end.isoformat(),
                }
            )
            conversation.metadata_json = metadata
            await self.session.flush()
        await self._audit(
            organization_id=organization_id,
            user_id=user_id,
            action="copilot.investigation.completed",
            entity_id=investigation.id,
            request_id=request_id,
            metadata={
                "intent": intent.intent,
                "evidence_count": len(evidence),
                "ml_findings": len(ml_findings),
                "synthetic": synthetic,
            },
        )
        await self._audit(
            organization_id=organization_id,
            user_id=user_id,
            action="copilot.evidence.accessed",
            entity_id=investigation.id,
            request_id=request_id,
            metadata={
                "sources": [bundle.source for bundle in bundles],
                "statuses": {bundle.source: bundle.status for bundle in bundles},
            },
        )
        return self._result(
            investigation=investigation,
            intent=intent,
            reasoning=reasoning,
            evidence=evidence,
            sources=sources,
            recommendations=recommendations,
        )

    async def get(self, *, organization_id: str, investigation_id: str) -> CopilotInvestigation:
        record = await self.investigations.get(
            organization_id=organization_id, entity_id=investigation_id
        )
        if record is None:
            from app.core.errors import NotFoundError

            raise NotFoundError("The investigation was not found.")
        return record

    async def list(
        self,
        *,
        organization_id: str,
        user_id: str,
        include_organization: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotInvestigation]:
        if include_organization:
            return await self.investigations.list_for_organization(
                organization_id=organization_id, limit=limit, offset=offset
            )
        return await self.investigations.list_for_user(
            organization_id=organization_id, user_id=user_id, limit=limit, offset=offset
        )

    async def result_for(
        self, *, organization_id: str, investigation_id: str, permissions: tuple[str, ...]
    ) -> InvestigationResult:
        record = await self.get(organization_id=organization_id, investigation_id=investigation_id)
        evidence_rows = await self.evidence.list_for_investigation(
            organization_id=organization_id, investigation_id=investigation_id
        )
        recommendations = await self.recommendations.list_for_investigation(
            organization_id=organization_id, investigation_id=investigation_id
        )
        intent = Intent(
            intent=record.intent,
            question=record.question,
            time_range=self._intent_time(record),
            asset_id=record.asset_id,
            production_line_id=record.production_line_id,
        )
        reasoning = ReasoningOutput(
            summary=record.summary,
            analysis="",
            hypotheses=record.hypotheses or [],
            recommended_checks=record.recommended_checks or [],
            unknowns=record.unknowns or [],
            limitations=record.limitations or [],
            suggested_action=record.suggested_action,
            provider=record.model_provider,
            model=record.model_name,
            used_llm=bool(record.model_provider),
        )
        evidence = [
            Evidence(
                evidence_id=row.evidence_id,
                source_type=row.source_type,
                source_id=row.source_id,
                evidence_category=row.evidence_category,
                retrieval_timestamp=row.retrieval_timestamp,
                asset_id=row.asset_id,
                tag_id=row.tag_id,
                timestamp=row.timestamp,
                observed_value=row.observed_value,
                observed_text=row.observed_text,
                unit=row.unit,
                quality=row.quality,
                provenance=row.provenance_json or {},
                details=row.details_json or {},
                synthetic=row.synthetic,
                limitations=row.limitations,
            )
            for row in evidence_rows
        ]
        del permissions
        return self._result(
            investigation=record,
            intent=intent,
            reasoning=reasoning,
            evidence=evidence,
            sources=record.source_references or [],
            recommendations=[
                {
                    "id": item.id,
                    "title": item.title,
                    "description": item.description,
                    "reason": item.reason,
                    "evidence_ids": item.evidence_ids,
                    "priority": item.priority,
                    "confidence_note": item.confidence_note,
                    "required_permission": item.required_permission,
                    "suggested_owner": item.suggested_owner,
                    "approval_required": item.approval_required,
                    "status": item.status,
                    "investigation_id": item.investigation_id,
                    "created_at": item.created_at.isoformat(),
                }
                for item in recommendations
            ],
        )

    async def _persist_clarification(
        self,
        *,
        organization_id: str,
        user_id: str,
        question: str,
        intent: Intent,
        conversation: Conversation | None,
        message_id: str | None,
    ) -> InvestigationResult:
        reasoning = ReasoningOutput(
            summary=intent.clarification_question or "More detail is required.",
            analysis=(
                "The request did not identify a machine or production line in this organization."
            ),
            unknowns=[intent.clarification_question or "Asset scope is missing."],
            limitations=["No evidence was retrieved because the asset scope is ambiguous."],
            used_llm=False,
        )
        record = await self._persist(
            organization_id=organization_id,
            user_id=user_id,
            question=question,
            intent=intent,
            conversation=conversation,
            message_id=message_id,
            status="needs_clarification",
            facts=[],
            calculations={},
            ml_findings=[],
            reasoning=reasoning,
            sources=[],
            synthetic=False,
            confidence="low",
        )
        return self._result(
            investigation=record,
            intent=intent,
            reasoning=reasoning,
            evidence=[],
            sources=[],
            recommendations=[],
        )

    async def _persist(
        self,
        *,
        organization_id: str,
        user_id: str,
        question: str,
        intent: Intent,
        conversation: Conversation | None,
        message_id: str | None,
        status: str,
        facts: list[dict[str, Any]],
        calculations: dict[str, Any],
        ml_findings: list[dict[str, Any]],
        reasoning: ReasoningOutput,
        sources: list[dict[str, Any]],
        synthetic: bool,
        confidence: str,
    ) -> CopilotInvestigation:
        record = await self.investigations.add(
            CopilotInvestigation(
                organization_id=organization_id,
                user_id=user_id,
                conversation_id=conversation.id if conversation else None,
                message_id=message_id,
                asset_id=intent.asset_id,
                production_line_id=intent.production_line_id,
                question=question[:4000],
                intent=intent.intent,
                status=status,
                time_start=intent.time_range.start,
                time_end=intent.time_range.end,
                summary=reasoning.summary[:8000],
                observed_facts=facts,
                calculations=calculations,
                ml_findings=ml_findings,
                hypotheses=reasoning.hypotheses,
                unknowns=reasoning.unknowns,
                limitations=reasoning.limitations,
                recommended_checks=reasoning.recommended_checks,
                source_references=sources,
                suggested_action=reasoning.suggested_action,
                confidence=confidence,
                synthetic=synthetic,
                model_provider=reasoning.provider,
                model_name=reasoning.model,
                metadata_json={
                    "intent": intent.as_dict(),
                    "used_llm": reasoning.used_llm,
                },
            )
        )
        return record

    async def _persist_evidence(
        self,
        *,
        organization_id: str,
        investigation_id: str,
        evidence: list[Evidence],
    ) -> None:
        for item in evidence:
            await self.evidence.add(
                CopilotEvidence(
                    organization_id=organization_id,
                    investigation_id=investigation_id,
                    evidence_id=item.evidence_id,
                    source_type=item.source_type,
                    source_id=item.source_id,
                    asset_id=item.asset_id,
                    tag_id=item.tag_id,
                    timestamp=item.timestamp,
                    observed_value=item.observed_value,
                    observed_text=item.observed_text,
                    unit=item.unit,
                    quality=item.quality,
                    evidence_category=item.evidence_category,
                    retrieval_timestamp=item.retrieval_timestamp,
                    provenance_json=item.provenance,
                    details_json=item.details,
                    synthetic=item.synthetic,
                    limitations=item.limitations,
                )
            )

    async def _persist_recommendations(
        self,
        *,
        organization_id: str,
        investigation_id: str,
        reasoning: ReasoningOutput,
    ) -> list[dict[str, Any]]:
        result = []
        for item in reasoning.recommended_checks:
            record = await self.recommendations.add(
                CopilotRecommendation(
                    organization_id=organization_id,
                    investigation_id=investigation_id,
                    title=item.get("title", "Recommended check")[:255],
                    description=item.get("description", "")[:4000],
                    reason=item.get("reason", "")[:4000],
                    evidence_ids=item.get("evidence_ids", []),
                    priority=item.get("priority", "normal"),
                    confidence_note=(
                        "Derived from retrieved evidence; verify before acting."
                        if reasoning.used_llm
                        else "Deterministic fallback recommendation."
                    ),
                    required_permission=COPILOT_USE,
                    approval_required=bool(item.get("requires_approval", False)),
                    status="proposed",
                    metadata_json={"used_llm": reasoning.used_llm},
                )
            )
            result.append(
                {
                    "id": record.id,
                    "title": record.title,
                    "description": record.description,
                    "reason": record.reason,
                    "evidence_ids": record.evidence_ids,
                    "priority": record.priority,
                    "confidence_note": record.confidence_note,
                    "required_permission": record.required_permission,
                    "suggested_owner": record.suggested_owner,
                    "approval_required": record.approval_required,
                    "status": record.status,
                    "investigation_id": investigation_id,
                    "created_at": record.created_at.isoformat(),
                }
            )
        return result

    def _facts_and_calculations(
        self, evidence: list[Evidence], intent: Intent
    ) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
        facts: list[dict[str, Any]] = []
        calculations: dict[str, Any] = {
            "sensors": {},
            "production": None,
            "quality": None,
            "correlations": [],
        }
        ml_findings: list[dict[str, Any]] = []
        for item in evidence:
            details = item.details or {}
            if item.source_type == "asset":
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "asset",
                        "statement": item.observed_text,
                        "evidence_ids": [item.evidence_id],
                        "details": details,
                    }
                )
            elif item.source_type in {"historian", "canary_historian"}:
                calculations["sensors"][item.tag_id or item.evidence_id] = details
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "sensor",
                        "statement": self._sensor_statement(item),
                        "value": item.observed_value,
                        "unit": item.unit,
                        "timestamp": item.timestamp.isoformat() if item.timestamp else None,
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "production":
                calculations["production"] = details
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "production",
                        "statement": (
                            f"Production in the retrieved window: "
                            f"{details.get('total_produced')} units produced, "
                            f"rejection rate {details.get('rejection_rate_percent')} percent."
                        ),
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "quality":
                calculations["quality"] = details
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "quality",
                        "statement": (
                            f"Reading quality: {details.get('quality_counts')}; "
                            f"bad {details.get('bad_percentage')} percent."
                        ),
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "ml_finding":
                ml_findings.append(
                    {
                        "finding_id": item.source_id,
                        "finding_type": details.get("finding_type"),
                        "severity": details.get("severity"),
                        "score": details.get("score"),
                        "sensor_name": details.get("sensor_name"),
                        "detected_at": details.get("detected_at"),
                        "model_name": details.get("model_name"),
                        "model_version": details.get("model_version"),
                        "confidence_note": details.get("confidence_note"),
                        "limitations": details.get("limitations"),
                        "synthetic": details.get("synthetic", item.synthetic),
                        "evidence_id": item.evidence_id,
                    }
                )
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "ml_finding",
                        "statement": (
                            f"Layer 06 finding {details.get('finding_type')} with "
                            f"severity {details.get('severity')}. "
                            "This is an anomaly indicator, not a confirmed failure."
                        ),
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "maintenance":
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "maintenance",
                        "statement": item.observed_text,
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "document":
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "document",
                        "statement": (
                            f"Document '{details.get('title')}', section {details.get('section')}."
                        ),
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "previous_investigation":
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "previous_investigation",
                        "statement": f"Previous investigation: {details.get('summary')}",
                        "evidence_ids": [item.evidence_id],
                    }
                )
            elif item.source_type == "shift_handover":
                facts.append(
                    {
                        "fact_id": item.evidence_id,
                        "category": "shift_handover",
                        "statement": item.observed_text,
                        "evidence_ids": [item.evidence_id],
                    }
                )
        del intent
        return facts, calculations, ml_findings

    def _sensor_statement(self, item: Evidence) -> str:
        details = item.details or {}
        if details.get("status") != "ok":
            return f"{details.get('sensor_name', 'Sensor')}: {details.get('reason', 'no data')}."
        return (
            f"{details.get('sensor_name', 'Sensor')}: latest {details.get('latest_value')} "
            f"{item.unit or ''}, mean {details.get('mean')}, "
            f"change {details.get('change_percent')} percent over "
            f"{details.get('observation_count')} observations."
        )

    async def _historical_comparison(self, organization_id: str, intent: Intent) -> dict[str, Any]:
        if not intent.asset_id and not intent.production_line_id:
            return {}
        length = intent.time_range.end - intent.time_range.start
        previous_start = intent.time_range.start - length
        current_series = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            tag_id=intent.tag_id,
            production_line_id=intent.production_line_id,
            start=intent.time_range.start,
            end=intent.time_range.end,
            max_tags=self.settings.copilot_max_tags,
        )
        previous_series = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            tag_id=intent.tag_id,
            production_line_id=intent.production_line_id,
            start=previous_start,
            end=intent.time_range.start,
            max_tags=self.settings.copilot_max_tags,
        )
        current_by_tag = {series.tag_id: sensor_summary(series) for series in current_series}
        previous_by_tag = {series.tag_id: sensor_summary(series) for series in previous_series}
        sensor_comparison = {
            tag_id: compare_sensor_summaries(current_by_tag[tag_id], previous_by_tag[tag_id])
            for tag_id in current_by_tag.keys() & previous_by_tag.keys()
        }
        current_production = production_summary(
            await self.adapter.load_production(
                organization_id=organization_id,
                machine_id=intent.asset_id,
                production_line_id=intent.production_line_id,
                start=intent.time_range.start,
                end=intent.time_range.end,
            )
        )
        previous_production = production_summary(
            await self.adapter.load_production(
                organization_id=organization_id,
                machine_id=intent.asset_id,
                production_line_id=intent.production_line_id,
                start=previous_start,
                end=intent.time_range.start,
            )
        )
        return {
            "current_window": {
                "start": intent.time_range.start.isoformat(),
                "end": intent.time_range.end.isoformat(),
            },
            "previous_window": {
                "start": previous_start.isoformat(),
                "end": intent.time_range.start.isoformat(),
            },
            "sensors": sensor_comparison,
            "production": compare_production_summaries(current_production, previous_production),
            "correlations": series_correlations(current_series),
            "limitations": "Comparison is descriptive; it is not a causal analysis.",
        }

    def _suggested_action(self, intent: Intent, evidence: list[Evidence]) -> dict[str, Any]:
        action_type = intent.requested_action_type or "inspection_request"
        evidence_ids = [item.evidence_id for item in evidence[:6]]
        return {
            "action_type": action_type,
            "title": f"Prepare {action_type.replace('_', ' ')}",
            "description": (
                "Review the Copilot investigation for "
                f"{intent.asset_code or 'the requested scope'} "
                "and complete the operational action."
            ),
            "reason": "The request explicitly asked for an operational action.",
            "evidence_ids": evidence_ids,
            "priority": "normal",
            "requires_approval": True,
        }

    def _confidence(self, evidence: list[Evidence], ml_findings: list[dict[str, Any]]) -> str:
        if not evidence:
            return "low"
        if ml_findings or len(evidence) >= 4:
            return "medium"
        return "low"

    def _intent_time(self, record: CopilotInvestigation) -> Any:
        from app.copilot.contracts import TimeRange

        start = record.time_start or record.created_at
        end = record.time_end or record.created_at
        return TimeRange(start=start, end=end, label="stored investigation window", kind="absolute")

    def _result(
        self,
        *,
        investigation: CopilotInvestigation,
        intent: Intent,
        reasoning: ReasoningOutput,
        evidence: list[Evidence],
        sources: list[dict[str, Any]],
        recommendations: list[dict[str, Any]],
    ) -> InvestigationResult:
        return InvestigationResult(
            investigation_id=investigation.id,
            organization_id=investigation.organization_id,
            user_id=investigation.user_id,
            asset_id=investigation.asset_id,
            question=investigation.question,
            intent=intent,
            status=investigation.status,
            summary=investigation.summary,
            observed_facts=investigation.observed_facts or [],
            calculations=investigation.calculations or {},
            ml_findings=investigation.ml_findings or [],
            hypotheses=investigation.hypotheses or [],
            unknowns=investigation.unknowns or [],
            limitations=investigation.limitations or [],
            recommended_checks=investigation.recommended_checks or [],
            recommendations=recommendations,
            evidence=[item.as_dict() for item in evidence],
            sources=sources,
            suggested_action=investigation.suggested_action,
            confidence=investigation.confidence or "low",
            synthetic=investigation.synthetic,
            provider=reasoning.provider,
            model=reasoning.model,
            created_at=investigation.created_at,
        )

    async def _audit(
        self,
        *,
        organization_id: str,
        user_id: str,
        action: str,
        entity_id: str,
        request_id: str | None,
        metadata: dict[str, Any],
    ) -> None:
        await self.audit.record(
            organization_id=organization_id,
            action=action,
            entity_type="copilot_investigation",
            entity_id=entity_id,
            actor_user_id=user_id,
            metadata=metadata,
            request_id=request_id,
            result="succeeded",
        )
