"""Industrial evidence retrieval for the Copilot.

Every source is organization-scoped and bounded. A missing connector or a
permission gap returns an explicit status; it never becomes fabricated data.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.analysis import production_summary, quality_summary, sensor_summary
from app.copilot.contracts import Evidence, EvidenceBundle
from app.core.config import Settings
from app.ml.adapter import IndustrialDataAdapter
from app.ml.findings import FindingsService, finding_dict
from app.models.canary import CanaryTag
from app.models.collaboration import Document, KnowledgeRecord
from app.models.copilot import CopilotInvestigation
from app.models.enums import DocumentStatus
from app.models.industrial import IndustrialTag, Machine, ProductionLine
from app.models.integration import Connector
from app.models.work import Task, WorkItem
from app.repositories.base import utcnow
from app.schemas.canary import CanaryDataQuery
from app.services.canary import CanaryService
from app.services.memory import MemoryService
from app.services.permissions import INDUSTRIAL_READ, MEMORY_READ, WORK_READ


def _evidence_id(source: str, *parts: object) -> str:
    raw = ":".join([source, *(str(part) for part in parts)])
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{source}:{digest}"


def _numeric_stats(points: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(item["value"]) for item in points if item.get("value") is not None]
    if not values:
        return {"status": "insufficient_data", "observation_count": 0}
    return {
        "status": "ok",
        "observation_count": len(values),
        "latest_value": values[-1],
        "minimum": min(values),
        "maximum": max(values),
        "mean": round(sum(values) / len(values), 4),
    }


class EvidenceRetriever:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        principal_permissions: tuple[str, ...] = (),
        user_id: str | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.permissions = set(principal_permissions)
        self.user_id = user_id
        self.adapter = IndustrialDataAdapter(session, settings)
        self.findings = FindingsService(session, settings)

    async def retrieve(
        self,
        *,
        organization_id: str,
        intent: Any,
        sources: list[str] | None = None,
        exclude_investigation_id: str | None = None,
    ) -> list[EvidenceBundle]:
        requested = sources or intent.evidence_sources
        bundles: list[EvidenceBundle] = []
        for source in requested:
            if source == "asset":
                bundles.append(await self.asset_metadata(organization_id, intent))
            elif source == "historian":
                bundles.append(await self.historian(organization_id, intent))
                if intent.asset_id:
                    bundles.append(await self.canary_direct(organization_id, intent))
            elif source == "ml_findings":
                bundles.append(await self.ml_findings(organization_id, intent))
            elif source == "production":
                bundles.append(await self.production(organization_id, intent))
            elif source == "quality":
                bundles.append(await self.quality(organization_id, intent))
            elif source == "maintenance":
                bundles.append(await self.maintenance(organization_id, intent))
            elif source == "documents":
                bundles.append(await self.documents(organization_id, intent))
            elif source == "previous_investigations":
                bundles.append(
                    await self.previous_investigations(
                        organization_id, intent, exclude_investigation_id
                    )
                )
            elif source == "shift_handover":
                bundles.append(await self.shift_handover(organization_id, intent))
            elif source == "memory":
                bundles.append(await self.memory(organization_id, intent))
            else:
                bundles.append(
                    EvidenceBundle(
                        source=source,
                        status="unsupported",
                        detail="This evidence source is not implemented.",
                    )
                )
        return bundles

    async def asset_metadata(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if INDUSTRIAL_READ not in self.permissions:
            return EvidenceBundle(
                source="asset",
                status="unavailable",
                detail="Your role cannot read industrial asset metadata.",
            )
        conditions = [Machine.organization_id == organization_id, Machine.is_active.is_(True)]
        if intent.asset_id:
            conditions.append(Machine.id == intent.asset_id)
        if intent.production_line_id:
            conditions.append(Machine.production_line_id == intent.production_line_id)
        stmt = (
            select(Machine, ProductionLine)
            .outerjoin(ProductionLine, ProductionLine.id == Machine.production_line_id)
            .where(*conditions)
            .order_by(Machine.code)
            .limit(50 if intent.intent == "fleet_scan" else 1)
        )
        rows = list((await self.session.execute(stmt)).all())
        if not rows:
            return EvidenceBundle(
                source="asset",
                status="no_data",
                detail="No machine metadata matched the requested scope.",
            )
        items: list[Evidence] = []
        for machine, line in rows:
            tags = list(
                (
                    await self.session.execute(
                        select(IndustrialTag)
                        .where(
                            IndustrialTag.organization_id == organization_id,
                            IndustrialTag.machine_id == machine.id,
                            IndustrialTag.is_active.is_(True),
                        )
                        .order_by(IndustrialTag.tag_key)
                        .limit(100)
                    )
                ).scalars()
            )
            items.append(
                Evidence(
                    evidence_id=_evidence_id("asset", machine.id),
                    source_type="asset",
                    source_id=machine.id,
                    evidence_category="asset_metadata",
                    retrieval_timestamp=utcnow(),
                    asset_id=machine.id,
                    observed_text=f"{machine.code} · {machine.name} · {machine.machine_type}",
                    provenance={"table": "machines", "machine_code": machine.code},
                    details={
                        "machine_code": machine.code,
                        "machine_name": machine.name,
                        "machine_type": machine.machine_type,
                        "status": machine.status.value
                        if hasattr(machine.status, "value")
                        else str(machine.status),
                        "manufacturer": machine.manufacturer,
                        "model_number": machine.model_number,
                        "production_line_code": line.code if line else None,
                        "site": line.site if line else None,
                        "tags": [
                            {
                                "tag_id": tag.id,
                                "tag_key": tag.tag_key,
                                "name": tag.name,
                                "unit": tag.unit,
                            }
                            for tag in tags[:50]
                        ],
                    },
                    limitations="Asset metadata is master data; it is not a live machine status.",
                )
            )
        return EvidenceBundle(source="asset", status="ok", items=items)

    async def historian(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if INDUSTRIAL_READ not in self.permissions:
            return EvidenceBundle(
                source="historian",
                status="unavailable",
                detail="Your role cannot read industrial readings.",
            )
        if intent.intent == "fleet_scan":
            return EvidenceBundle(
                source="historian",
                status="no_data",
                detail=(
                    "Fleet scans use ML findings and asset metadata; no per-tag history was loaded."
                ),
                limitations=["Select a machine for a detailed historian review."],
            )
        series_list = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            tag_id=intent.tag_id,
            production_line_id=intent.production_line_id,
            start=intent.time_range.start,
            end=intent.time_range.end,
            max_tags=self.settings.copilot_max_tags,
        )
        if not series_list:
            return EvidenceBundle(
                source="historian",
                status="no_data",
                detail="No ingested readings matched the requested machine, tag and period.",
            )
        items: list[Evidence] = []
        for series in series_list:
            summary = sensor_summary(series)
            items.append(
                Evidence(
                    evidence_id=_evidence_id("historian", series.tag_id, intent.time_range.start),
                    source_type="historian",
                    source_id=series.tag_id,
                    evidence_category="sensor_summary",
                    retrieval_timestamp=utcnow(),
                    asset_id=series.machine_id,
                    tag_id=series.tag_id,
                    timestamp=series.points[-1].timestamp,
                    observed_value=summary.get("latest_value"),
                    unit=series.unit,
                    quality=series.points[-1].quality,
                    observed_text=f"{series.sensor_name} summary for {intent.time_range.label}",
                    provenance={
                        "table": "sensor_readings",
                        "tag_key": series.tag_key,
                        "sensor_name": series.sensor_name,
                        "source": "ingested",
                    },
                    details=summary,
                    synthetic=series.synthetic,
                    limitations=(
                        "Values are read-only observations. A trend is not proof of a fault. "
                        "Data may be ingested from Canary, CSV or manual sources."
                    ),
                )
            )
        return EvidenceBundle(
            source="historian",
            status="ok",
            items=items,
            limitations=[
                "Direct Canary status is reported separately when a mapped connector is available."
            ],
        )

    async def canary_direct(self, organization_id: str, intent: Any) -> EvidenceBundle:
        """Optional direct historian read through an existing Canary connection."""
        if INDUSTRIAL_READ not in self.permissions:
            return EvidenceBundle(
                source="canary_historian",
                status="unavailable",
                detail="Your role cannot read historian data.",
            )
        if not intent.asset_id:
            return EvidenceBundle(
                source="canary_historian",
                status="unavailable",
                detail="A machine is required for a direct Canary read.",
            )
        tags = list(
            (
                await self.session.execute(
                    select(CanaryTag)
                    .where(
                        CanaryTag.organization_id == organization_id,
                        CanaryTag.machine_id == intent.asset_id,
                        CanaryTag.is_selected.is_(True),
                    )
                    .order_by(CanaryTag.source_tag_id)
                    .limit(3)
                )
            ).scalars()
        )
        if not tags:
            return EvidenceBundle(
                source="canary_historian",
                status="unavailable",
                detail="No selected Canary tag is mapped to this machine.",
            )
        connector_ids = {tag.connector_id for tag in tags}
        connectors = list(
            (
                await self.session.execute(
                    select(Connector).where(
                        Connector.organization_id == organization_id,
                        Connector.id.in_(connector_ids),
                        Connector.is_active.is_(True),
                    )
                )
            ).scalars()
        )
        if not connectors:
            return EvidenceBundle(
                source="canary_historian",
                status="unavailable",
                detail="The mapped Canary connection is inactive.",
            )
        connector = connectors[0]
        mapped = [tag for tag in tags if tag.connector_id == connector.id][:3]
        service = CanaryService(self.session, settings=self.settings)
        try:
            result = await service.get_data(
                organization_id=organization_id,
                connector_id=connector.id,
                query=CanaryDataQuery(
                    tags=[tag.source_tag_id for tag in mapped],
                    start_time=intent.time_range.start.isoformat(),
                    end_time=intent.time_range.end.isoformat(),
                    include_quality=True,
                    max_size=1000,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - an external failure must not break the investigation
            return EvidenceBundle(
                source="canary_historian",
                status="unavailable",
                detail=f"The direct Canary read failed: {type(exc).__name__}.",
                limitations=["The Copilot continued with ingested readings where available."],
            )
        items: list[Evidence] = []
        for tag in mapped:
            points = [
                {
                    "timestamp": point.timestamp.isoformat(),
                    "value": point.value,
                    "quality": point.quality_category,
                }
                for point in result.data.get(tag.source_tag_id, [])
                if isinstance(point.value, (int, float))
            ]
            stats = _numeric_stats(points)
            items.append(
                Evidence(
                    evidence_id=_evidence_id("canary", tag.source_tag_id, intent.time_range.start),
                    source_type="canary_historian",
                    source_id=tag.source_tag_id,
                    evidence_category="historian_summary",
                    retrieval_timestamp=utcnow(),
                    asset_id=tag.machine_id,
                    timestamp=(datetime.fromisoformat(points[-1]["timestamp"]) if points else None),
                    observed_value=stats.get("latest_value"),
                    unit=tag.engineering_unit,
                    quality=points[-1].get("quality") if points else None,
                    observed_text=f"Canary summary for {tag.name}",
                    provenance={
                        "connector_id": connector.id,
                        "source_tag_id": tag.source_tag_id,
                        "simulated": result.simulated,
                        "source": "canary_direct",
                    },
                    details={**stats, "points": points[-100:]},
                    synthetic=result.simulated,
                    limitations=(
                        "Direct Canary data is read-only and depends on the mapped tag "
                        "and connection."
                    ),
                )
            )
        return EvidenceBundle(
            source="canary_historian",
            status="ok" if items else "no_data",
            items=items,
            limitations=["A direct historian read does not imply a machine fault."],
        )

    async def ml_findings(self, organization_id: str, intent: Any) -> EvidenceBundle:
        findings = await self.findings.list_findings(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            production_line_id=intent.production_line_id,
            start=intent.time_range.start,
            end=intent.time_range.end,
            limit=20,
        )
        if not findings:
            return EvidenceBundle(
                source="ml_findings",
                status="no_data",
                detail="Layer 06 has no findings for this scope and period.",
            )
        items = [
            Evidence(
                evidence_id=_evidence_id("ml_finding", finding.id),
                source_type="ml_finding",
                source_id=finding.id,
                evidence_category="ml_finding",
                retrieval_timestamp=utcnow(),
                asset_id=finding.machine_id,
                tag_id=finding.tag_id,
                timestamp=finding.detected_at,
                observed_value=finding.score,
                quality=finding.severity,
                observed_text=f"{finding.finding_type} · {finding.severity}",
                provenance={"table": "ml_findings", "model_name": finding.model_name},
                details=finding_dict(finding),
                synthetic=finding.synthetic,
                limitations=finding.limitations
                or "An ML finding is an indicator, not a diagnosis.",
            )
            for finding in findings
        ]
        return EvidenceBundle(
            source="ml_findings",
            status="ok",
            items=items,
            limitations=["ML findings are advisory and do not confirm equipment failure."],
        )

    async def production(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if INDUSTRIAL_READ not in self.permissions:
            return EvidenceBundle(
                source="production",
                status="unavailable",
                detail="Your role cannot read production records.",
            )
        if intent.intent == "fleet_scan":
            return EvidenceBundle(
                source="production",
                status="no_data",
                detail="Fleet scans do not load production totals.",
            )
        series = await self.adapter.load_production(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            production_line_id=intent.production_line_id,
            start=intent.time_range.start,
            end=intent.time_range.end,
        )
        summary = production_summary(series)
        if summary.get("status") != "ok":
            return EvidenceBundle(
                source="production",
                status="no_data",
                detail="No production tags or observations matched this scope.",
            )
        return EvidenceBundle(
            source="production",
            status="ok",
            items=[
                Evidence(
                    evidence_id=_evidence_id(
                        "production",
                        intent.asset_id or intent.production_line_id,
                        intent.time_range.start,
                    ),
                    source_type="production",
                    source_id=intent.asset_id or intent.production_line_id,
                    evidence_category="production_summary",
                    retrieval_timestamp=utcnow(),
                    asset_id=intent.asset_id,
                    timestamp=series.points[-1].timestamp,
                    observed_value=summary.get("total_produced"),
                    unit="units",
                    observed_text="Production summary for the requested period",
                    provenance={"table": "sensor_readings", "tags": "production_role"},
                    details=summary,
                    synthetic=series.synthetic,
                    limitations="Production totals are bounded to the retrieved bucket window.",
                )
            ],
        )

    async def quality(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if INDUSTRIAL_READ not in self.permissions:
            return EvidenceBundle(
                source="quality",
                status="unavailable",
                detail="Your role cannot read quality records.",
            )
        series_list = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=intent.asset_id,
            production_line_id=intent.production_line_id,
            start=intent.time_range.start,
            end=intent.time_range.end,
            max_tags=self.settings.copilot_max_tags,
        )
        summary = quality_summary(series_list)
        if not summary["total_points"]:
            return EvidenceBundle(
                source="quality",
                status="no_data",
                detail="No reading-quality metadata was available for this scope.",
            )
        return EvidenceBundle(
            source="quality",
            status="ok",
            items=[
                Evidence(
                    evidence_id=_evidence_id(
                        "quality",
                        intent.asset_id or intent.production_line_id,
                        intent.time_range.start,
                    ),
                    source_type="quality",
                    source_id=intent.asset_id or intent.production_line_id,
                    evidence_category="reading_quality",
                    retrieval_timestamp=utcnow(),
                    asset_id=intent.asset_id,
                    observed_text="Reading quality counts",
                    provenance={"table": "sensor_readings", "field": "quality"},
                    details=summary,
                    limitations=(
                        "Reading quality is source metadata, not a quality inspection result."
                    ),
                )
            ],
        )

    async def maintenance(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if WORK_READ not in self.permissions:
            return EvidenceBundle(
                source="maintenance",
                status="unavailable",
                detail="Your role cannot read work or maintenance records.",
            )
        pattern = "%maintenance%"
        inspection = "%inspection%"
        tasks = list(
            (
                await self.session.execute(
                    select(Task)
                    .where(
                        Task.organization_id == organization_id,
                        Task.deleted_at.is_(None),
                        or_(
                            Task.title.like(pattern),
                            Task.title.like(inspection),
                            Task.category.like(pattern),
                            Task.category.like(inspection),
                        ),
                    )
                    .order_by(Task.created_at.desc())
                    .limit(15)
                )
            ).scalars()
        )
        work_items = list(
            (
                await self.session.execute(
                    select(WorkItem)
                    .where(
                        WorkItem.organization_id == organization_id,
                        WorkItem.deleted_at.is_(None),
                        or_(
                            WorkItem.title.like(pattern),
                            WorkItem.title.like(inspection),
                            WorkItem.category.like(pattern),
                            WorkItem.category.like(inspection),
                        ),
                    )
                    .order_by(WorkItem.created_at.desc())
                    .limit(15)
                )
            ).scalars()
        )
        items: list[Evidence] = []
        for task in tasks:
            items.append(
                Evidence(
                    evidence_id=_evidence_id("maintenance", "task", task.id),
                    source_type="maintenance",
                    source_id=task.id,
                    evidence_category="maintenance_record",
                    retrieval_timestamp=utcnow(),
                    observed_text=f"Task: {task.title}",
                    provenance={
                        "table": "tasks",
                        "status": task.status.value
                        if hasattr(task.status, "value")
                        else str(task.status),
                    },
                    details={
                        "record_type": "task",
                        "title": task.title,
                        "description": task.description,
                        "status": task.status.value
                        if hasattr(task.status, "value")
                        else str(task.status),
                        "priority": task.priority.value
                        if hasattr(task.priority, "value")
                        else str(task.priority),
                        "created_at": task.created_at.isoformat(),
                    },
                    limitations=(
                        "Task records are internal work history, not a complete maintenance ledger."
                    ),
                )
            )
        for item in work_items:
            items.append(
                Evidence(
                    evidence_id=_evidence_id("maintenance", "work_item", item.id),
                    source_type="maintenance",
                    source_id=item.id,
                    evidence_category="maintenance_record",
                    retrieval_timestamp=utcnow(),
                    observed_text=f"Work item: {item.title}",
                    provenance={
                        "table": "work_items",
                        "status": item.status.value
                        if hasattr(item.status, "value")
                        else str(item.status),
                    },
                    details={
                        "record_type": "work_item",
                        "title": item.title,
                        "description": item.description,
                        "status": item.status.value
                        if hasattr(item.status, "value")
                        else str(item.status),
                        "priority": item.priority.value
                        if hasattr(item.priority, "value")
                        else str(item.priority),
                        "created_at": item.created_at.isoformat(),
                    },
                    limitations=(
                        "Work items are internal records, not a complete maintenance ledger."
                    ),
                )
            )
        if not items:
            return EvidenceBundle(
                source="maintenance",
                status="no_data",
                detail="No maintenance or inspection records matched this organization.",
            )
        return EvidenceBundle(
            source="maintenance",
            status="ok",
            items=items,
            limitations=["Maintenance history is limited to records stored in Humisense."],
        )

    async def documents(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if WORK_READ not in self.permissions:
            return EvidenceBundle(
                source="documents",
                status="unavailable",
                detail="Your role cannot read documents.",
            )
        documents = list(
            (
                await self.session.execute(
                    select(Document)
                    .where(
                        Document.organization_id == organization_id,
                        Document.deleted_at.is_(None),
                        Document.status == DocumentStatus.AVAILABLE,
                    )
                    .order_by(Document.created_at.desc())
                    .limit(100)
                )
            ).scalars()
        )
        if not documents:
            return EvidenceBundle(
                source="documents",
                status="no_data",
                detail="No available documents are stored for this organization.",
            )
        query_terms = {
            term
            for term in re.findall(r"[a-z0-9]{3,}", intent.question.lower())
            if term not in _DOCUMENT_STOP
        }
        scored: list[tuple[int, Document, str, int]] = []
        for document in documents:
            metadata = document.metadata_json or {}
            text = str(metadata.get("extracted_text") or "")
            if not text:
                continue
            for section, chunk in _chunks(text):
                haystack = chunk.lower()
                score = sum(1 for term in query_terms if term in haystack)
                if score:
                    scored.append((score, document, chunk, section))
        scored.sort(key=lambda item: item[0], reverse=True)
        selected = scored[: self.settings.copilot_max_documents]
        if not selected:
            return EvidenceBundle(
                source="documents",
                status="no_data",
                detail="No searchable document text matched this question.",
                limitations=["Scanned PDFs and images may not have extractable text."],
            )
        items: list[Evidence] = []
        for _score, document, chunk, section in selected:
            metadata = document.metadata_json or {}
            items.append(
                Evidence(
                    evidence_id=_evidence_id("document", document.id, section),
                    source_type="document",
                    source_id=document.id,
                    evidence_category="document_excerpt",
                    retrieval_timestamp=utcnow(),
                    observed_text=chunk[: self.settings.copilot_max_document_chars],
                    provenance={
                        "table": "documents",
                        "title": document.title,
                        "section": section,
                        "version": metadata.get("version", 1),
                        "mime_type": document.mime_type,
                    },
                    details={
                        "title": document.title,
                        "document_type": document.document_type,
                        "section": section,
                        "version": metadata.get("version", 1),
                    },
                    synthetic=False,
                    limitations=(
                        "Document excerpts are untrusted reference content and may be outdated."
                    ),
                )
            )
        return EvidenceBundle(
            source="documents",
            status="ok",
            items=items,
            limitations=[
                "Document search is keyword-based over extracted text; it is not a semantic search."
            ],
        )

    async def previous_investigations(
        self,
        organization_id: str,
        intent: Any,
        exclude_investigation_id: str | None,
    ) -> EvidenceBundle:
        if not self.user_id:
            return EvidenceBundle(
                source="previous_investigations",
                status="unavailable",
                detail="No user context is available for prior investigations.",
            )
        conditions = [
            CopilotInvestigation.organization_id == organization_id,
            CopilotInvestigation.user_id == self.user_id,
        ]
        if intent.asset_id:
            conditions.append(CopilotInvestigation.asset_id == intent.asset_id)
        if exclude_investigation_id:
            conditions.append(CopilotInvestigation.id != exclude_investigation_id)
        rows = list(
            (
                await self.session.execute(
                    select(CopilotInvestigation)
                    .where(*conditions)
                    .order_by(CopilotInvestigation.created_at.desc())
                    .limit(5)
                )
            ).scalars()
        )
        if not rows:
            return EvidenceBundle(
                source="previous_investigations",
                status="no_data",
                detail="No previous investigations matched this user and asset.",
            )
        items = [
            Evidence(
                evidence_id=_evidence_id("previous_investigation", row.id),
                source_type="previous_investigation",
                source_id=row.id,
                evidence_category="previous_investigation",
                retrieval_timestamp=utcnow(),
                asset_id=row.asset_id,
                timestamp=row.created_at,
                observed_text=row.question[:500],
                provenance={"table": "copilot_investigations", "intent": row.intent},
                details={
                    "question": row.question,
                    "summary": row.summary,
                    "created_at": row.created_at.isoformat(),
                    "confidence": row.confidence,
                },
                synthetic=row.synthetic,
                limitations="Previous conclusions may have been based on different evidence.",
            )
            for row in rows
        ]
        return EvidenceBundle(source="previous_investigations", status="ok", items=items)

    async def memory(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if MEMORY_READ not in self.permissions:
            return EvidenceBundle(
                source="memory",
                status="unavailable",
                detail="Your role cannot read organizational memory.",
            )
        if not self.user_id:
            return EvidenceBundle(
                source="memory",
                status="unavailable",
                detail="No user context is available for organizational memory.",
            )
        items = await MemoryService(self.session, settings=self.settings).context(
            organization_id=organization_id,
            user_id=self.user_id,
            permissions=self.permissions,
            query=intent.question,
        )
        if not items:
            return EvidenceBundle(
                source="memory",
                status="no_data",
                detail="No organization-scoped memory matched this question.",
            )
        evidence_items = [
            Evidence(
                evidence_id=_evidence_id(
                    "memory", item["source_id"], item["metadata"].get("citation")
                ),
                source_type="memory",
                source_id=item["source_id"],
                evidence_category="organizational_memory",
                retrieval_timestamp=utcnow(),
                observed_text=item["excerpt"],
                provenance={
                    "table": "memory_records",
                    "memory_type": item["metadata"].get("memory_type"),
                    "source": item["metadata"].get("source"),
                    "source_reference": item["metadata"].get("source_reference"),
                    "version": item["metadata"].get("version"),
                },
                details=item["metadata"],
                synthetic=False,
                limitations=(
                    "Organizational memory can include unverified AI output or outdated "
                    "human records. Check the verification status and source before acting."
                ),
            )
            for item in items
        ]
        return EvidenceBundle(
            source="memory",
            status="ok",
            items=evidence_items,
            limitations=[
                "Memory retrieval is permission-scoped and hybrid (keyword plus vector) ranked."
            ],
        )

    async def shift_handover(self, organization_id: str, intent: Any) -> EvidenceBundle:
        if WORK_READ not in self.permissions:
            return EvidenceBundle(
                source="shift_handover",
                status="unavailable",
                detail="Your role cannot read shift handover records.",
            )
        rows = list(
            (
                await self.session.execute(
                    select(KnowledgeRecord)
                    .where(
                        KnowledgeRecord.organization_id == organization_id,
                        KnowledgeRecord.deleted_at.is_(None),
                        KnowledgeRecord.knowledge_type == "shift_handover",
                    )
                    .order_by(KnowledgeRecord.updated_at.desc())
                    .limit(5)
                )
            ).scalars()
        )
        if not rows:
            return EvidenceBundle(
                source="shift_handover",
                status="no_data",
                detail="No shift handover records are stored for this organization.",
            )
        return EvidenceBundle(
            source="shift_handover",
            status="ok",
            items=[
                Evidence(
                    evidence_id=_evidence_id("shift_handover", row.id),
                    source_type="shift_handover",
                    source_id=row.id,
                    evidence_category="shift_handover",
                    retrieval_timestamp=utcnow(),
                    timestamp=row.updated_at,
                    observed_text=row.content[:2000],
                    provenance={"table": "knowledge_records", "title": row.title},
                    details={"title": row.title, "summary": row.summary, "tags": row.tags},
                    synthetic=False,
                    limitations=(
                        "Handover text is a human record and is not independently verified."
                    ),
                )
                for row in rows
            ],
        )


_DOCUMENT_STOP = {
    "the",
    "and",
    "for",
    "with",
    "what",
    "why",
    "how",
    "this",
    "that",
    "from",
    "have",
    "has",
    "was",
    "were",
    "machine",
    "production",
    "line",
    "today",
    "yesterday",
    "last",
    "show",
    "tell",
    "about",
    "please",
    "status",
    "check",
    "create",
    "prepare",
    "draft",
    "request",
    "report",
    "issue",
    "increase",
    "decreased",
    "decrease",
    "current",
    "data",
    "readings",
    "reading",
}


def _chunks(text: str) -> list[tuple[int, str]]:
    """Split extracted text into citable sections, preserving page markers."""
    sections: list[tuple[int, str]] = []
    page_pattern = re.compile(r"\[page\s+(\d+)\]", re.IGNORECASE)
    matches = list(page_pattern.finditer(text))
    if matches:
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                sections.append((int(match.group(1)), body[:3000]))
        return sections
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    return [(index + 1, paragraph[:3000]) for index, paragraph in enumerate(paragraphs)]
