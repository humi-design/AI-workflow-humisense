"""Structured findings, alert-fatigue controls and feedback."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.ml.contracts import FindingDraft
from app.models.industrial import Machine, ProductionLine
from app.models.ml import MLFinding, MLFindingFeedback, MLSuppressedFinding
from app.repositories.base import utcnow
from app.services.operations import AuditService

SEVERITIES = ("informational", "low", "medium", "high", "critical")
SEVERITY_RANK = {value: index for index, value in enumerate(SEVERITIES)}
FEEDBACK_VALUES = ("useful", "false_alarm", "already_known", "requires_investigation", "resolved")


def finding_dict(finding: MLFinding) -> dict[str, Any]:
    return {
        "id": finding.id,
        "finding_id": finding.id,
        "tenant_id": finding.organization_id,
        "machine_id": finding.machine_id,
        "tag_id": finding.tag_id,
        "site": None,
        "production_line_id": None,
        "sensor_name": finding.sensor_name,
        "finding_type": finding.finding_type,
        "severity": finding.severity,
        "score": finding.score,
        "evidence": finding.evidence_json,
        "model_name": finding.model_name,
        "model_version": finding.model_version,
        "detected_at": finding.detected_at,
        "confidence_note": finding.confidence_note,
        "limitations": finding.limitations,
        "status": finding.status,
        "synthetic": finding.synthetic,
        "dedupe_key": finding.dedupe_key,
        "suppressed_count": 0,
        "acknowledged_at": finding.acknowledged_at,
        "resolved_at": finding.resolved_at,
        "created_at": finding.created_at,
    }


class FindingsService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditService(session)

    async def _suppress(self, draft: FindingDraft, reason: str) -> None:
        self.session.add(
            MLSuppressedFinding(
                organization_id=draft.evidence["tenant_id"],
                machine_id=draft.machine_id,
                tag_id=draft.tag_id,
                finding_type=draft.finding_type,
                dedupe_key=draft.dedupe_key,
                reason=reason,
                severity=draft.severity,
                evidence_json=draft.evidence,
                suppressed_at=utcnow(),
            )
        )
        await self.session.flush()

    async def create(
        self,
        draft: FindingDraft,
        *,
        shadow: bool = False,
        minimum_severity: str = "informational",
    ) -> MLFinding | None:
        organization_id = draft.evidence["tenant_id"]
        if shadow:
            await self._suppress(draft, "shadow_model")
            return None
        if SEVERITY_RANK.get(draft.severity, 0) < SEVERITY_RANK.get(minimum_severity, 0):
            await self._suppress(draft, "below_severity_threshold")
            return None
        now = utcnow()
        dedupe_since = now - timedelta(minutes=self.settings.ml_dedupe_window_minutes)
        existing = (
            await self.session.execute(
                select(MLFinding.id).where(
                    MLFinding.organization_id == organization_id,
                    MLFinding.dedupe_key == draft.dedupe_key,
                    MLFinding.status.in_(("open", "acknowledged")),
                    MLFinding.detected_at >= dedupe_since,
                )
            )
        ).scalar_one_or_none()
        if existing:
            await self._suppress(draft, "duplicate")
            return None
        cooldown_since = now - timedelta(minutes=self.settings.ml_cooldown_minutes)
        if draft.machine_id:
            cooldown = (
                await self.session.execute(
                    select(MLFinding.id).where(
                        MLFinding.organization_id == organization_id,
                        MLFinding.machine_id == draft.machine_id,
                        MLFinding.finding_type == draft.finding_type,
                        MLFinding.detected_at >= cooldown_since,
                    )
                )
            ).scalar_one_or_none()
            if cooldown:
                await self._suppress(draft, "cooldown")
                return None
            hour_since = now - timedelta(hours=1)
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(MLFinding)
                    .where(
                        MLFinding.organization_id == organization_id,
                        MLFinding.machine_id == draft.machine_id,
                        MLFinding.detected_at >= hour_since,
                    )
                )
            ).scalar_one()
            if int(count) >= self.settings.ml_max_findings_per_machine_hour:
                await self._suppress(draft, "finding_cap")
                return None
        finding = MLFinding(
            organization_id=organization_id,
            machine_id=draft.machine_id,
            tag_id=draft.tag_id,
            sensor_name=draft.sensor_name,
            finding_type=draft.finding_type,
            severity=draft.severity,
            score=draft.score,
            evidence_json=draft.evidence,
            model_name=draft.model_name,
            model_version=draft.model_version,
            detected_at=draft.detected_at,
            confidence_note=draft.confidence_note,
            limitations=draft.limitations,
            status="open",
            synthetic=draft.synthetic,
            dedupe_key=draft.dedupe_key,
        )
        self.session.add(finding)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.finding.created",
            entity_type="ml_finding",
            entity_id=finding.id,
            after={"finding_type": finding.finding_type, "severity": finding.severity},
            result="succeeded",
        )
        return finding

    async def list_findings(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        site: str | None = None,
        production_line_id: str | None = None,
        sensor_name: str | None = None,
        finding_type: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MLFinding]:
        conditions = [MLFinding.organization_id == organization_id]
        if machine_id:
            conditions.append(MLFinding.machine_id == machine_id)
        if sensor_name:
            conditions.append(MLFinding.sensor_name == sensor_name)
        if finding_type:
            conditions.append(MLFinding.finding_type == finding_type)
        if severity:
            conditions.append(MLFinding.severity == severity)
        if status:
            conditions.append(MLFinding.status == status)
        if start:
            conditions.append(MLFinding.detected_at >= start)
        if end:
            conditions.append(MLFinding.detected_at <= end)
        stmt = select(MLFinding)
        if site or production_line_id:
            stmt = stmt.join(Machine, Machine.id == MLFinding.machine_id).join(
                ProductionLine, ProductionLine.id == Machine.production_line_id
            )
            if site:
                conditions.append(ProductionLine.site == site)
            if production_line_id:
                conditions.append(Machine.production_line_id == production_line_id)
        stmt = stmt.where(*conditions)
        stmt = (
            stmt.order_by(MLFinding.detected_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def count_findings(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        site: str | None = None,
        production_line_id: str | None = None,
        sensor_name: str | None = None,
        finding_type: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> int:
        conditions = [MLFinding.organization_id == organization_id]
        if machine_id:
            conditions.append(MLFinding.machine_id == machine_id)
        if sensor_name:
            conditions.append(MLFinding.sensor_name == sensor_name)
        if finding_type:
            conditions.append(MLFinding.finding_type == finding_type)
        if severity:
            conditions.append(MLFinding.severity == severity)
        if status:
            conditions.append(MLFinding.status == status)
        if start:
            conditions.append(MLFinding.detected_at >= start)
        if end:
            conditions.append(MLFinding.detected_at <= end)
        stmt = select(func.count()).select_from(MLFinding)
        if site or production_line_id:
            stmt = stmt.join(Machine, Machine.id == MLFinding.machine_id).join(
                ProductionLine, ProductionLine.id == Machine.production_line_id
            )
            if site:
                conditions.append(ProductionLine.site == site)
            if production_line_id:
                conditions.append(Machine.production_line_id == production_line_id)
        return int((await self.session.execute(stmt.where(*conditions))).scalar_one())

    async def get(self, *, organization_id: str, finding_id: str) -> MLFinding:
        finding = (
            await self.session.execute(
                select(MLFinding).where(
                    MLFinding.id == finding_id, MLFinding.organization_id == organization_id
                )
            )
        ).scalar_one_or_none()
        if finding is None:
            raise NotFoundError("The finding was not found.")
        return finding

    async def feedback(
        self,
        *,
        organization_id: str,
        finding_id: str,
        user_id: str,
        role: str | None,
        value: str,
        comment: str | None,
    ) -> MLFindingFeedback:
        if value not in FEEDBACK_VALUES:
            raise BadRequestError("Unsupported feedback value.")
        await self.get(organization_id=organization_id, finding_id=finding_id)
        item = MLFindingFeedback(
            organization_id=organization_id,
            finding_id=finding_id,
            user_id=user_id,
            role=role,
            feedback=value,
            comment=comment,
        )
        self.session.add(item)
        await self.session.flush()
        await self.session.refresh(item)
        await self.audit.record(
            organization_id=organization_id,
            action="ml.finding.feedback",
            entity_type="ml_finding",
            entity_id=finding_id,
            actor_user_id=user_id,
            after={"feedback": value},
            result="succeeded",
        )
        return item

    async def acknowledge(
        self, *, organization_id: str, finding_id: str, user_id: str
    ) -> MLFinding:
        finding = await self.get(organization_id=organization_id, finding_id=finding_id)
        finding.status = "acknowledged"
        finding.acknowledged_at = utcnow()
        finding.acknowledged_by_user_id = user_id
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.finding.acknowledged",
            entity_type="ml_finding",
            entity_id=finding_id,
            actor_user_id=user_id,
            result="succeeded",
        )
        return finding

    async def resolve(self, *, organization_id: str, finding_id: str, user_id: str) -> MLFinding:
        finding = await self.get(organization_id=organization_id, finding_id=finding_id)
        finding.status = "resolved"
        finding.resolved_at = utcnow()
        finding.resolved_by_user_id = user_id
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.finding.resolved",
            entity_type="ml_finding",
            entity_id=finding_id,
            actor_user_id=user_id,
            result="succeeded",
        )
        return finding

    async def summary(self, *, organization_id: str) -> dict[str, Any]:
        by_severity = dict(
            (
                await self.session.execute(
                    select(MLFinding.severity, func.count())
                    .where(MLFinding.organization_id == organization_id)
                    .group_by(MLFinding.severity)
                )
            ).all()
        )
        by_type = dict(
            (
                await self.session.execute(
                    select(MLFinding.finding_type, func.count())
                    .where(MLFinding.organization_id == organization_id)
                    .group_by(MLFinding.finding_type)
                )
            ).all()
        )
        open_count = (
            await self.session.execute(
                select(func.count())
                .select_from(MLFinding)
                .where(
                    MLFinding.organization_id == organization_id,
                    MLFinding.status == "open",
                )
            )
        ).scalar_one()
        high = (
            await self.session.execute(
                select(func.count())
                .select_from(MLFinding)
                .where(
                    MLFinding.organization_id == organization_id,
                    MLFinding.severity.in_(("high", "critical")),
                    MLFinding.status != "resolved",
                )
            )
        ).scalar_one()
        suppressed = (
            await self.session.execute(
                select(func.count())
                .select_from(MLSuppressedFinding)
                .where(MLSuppressedFinding.organization_id == organization_id)
            )
        ).scalar_one()
        return {
            "open_findings": int(open_count),
            "high_severity_findings": int(high),
            "suppressed_findings": int(suppressed),
            "by_severity": {key: int(value) for key, value in by_severity.items()},
            "by_type": {key: int(value) for key, value in by_type.items()},
        }

    async def feedback_summary(self, *, organization_id: str) -> dict[str, Any]:
        rows = (
            await self.session.execute(
                select(
                    MLFindingFeedback.feedback,
                    MLFinding.model_name,
                    MLFinding.model_version,
                    MLFinding.finding_type,
                    func.count(),
                )
                .join(MLFinding, MLFinding.id == MLFindingFeedback.finding_id)
                .where(MLFindingFeedback.organization_id == organization_id)
                .group_by(
                    MLFindingFeedback.feedback,
                    MLFinding.model_name,
                    MLFinding.model_version,
                    MLFinding.finding_type,
                )
            )
        ).all()
        return {
            "items": [
                {
                    "feedback": feedback,
                    "model_name": model_name,
                    "model_version": model_version,
                    "finding_type": finding_type,
                    "count": int(count),
                }
                for feedback, model_name, model_version, finding_type, count in rows
            ]
        }
