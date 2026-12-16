"""Tenant-aware retention policies, dry-run and safe batch deletion."""

from __future__ import annotations

import logging
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_ROOT, Settings
from app.core.errors import BadRequestError, NotFoundError
from app.models.collaboration import Conversation, Document, Message
from app.models.ingestion import ConnectorDelivery, ConnectorRun
from app.models.integration import SourceEvent
from app.models.operations import AuditEvent
from app.models.platform import AgentRun, AgentRunStep, LLMUsageEvent, RetentionPolicy, RetentionRun
from app.repositories.platform import RetentionPolicyRepository, RetentionRunRepository
from app.services.operations import AuditService

logger = logging.getLogger(__name__)

DATA_CLASSES = {
    "industrial_telemetry": "Sensor readings and industrial time-series values.",
    "raw_connector_payloads": "Raw inbound source-event payloads.",
    "normalized_readings": "Normalized readings retained for analysis.",
    "audit_events": "Audit trail records; protected by a minimum retention floor.",
    "documents": "Uploaded documents and their stored versions.",
    "temporary_attachments": "Temporary document artifacts.",
    "webhook_events": "Connector delivery records and webhook history.",
    "agent_execution_logs": "Agent run and step logs.",
    "application_logs": "Process logs are rotated by the hosting layer, not the database.",
    "synchronization_history": "Connector run history.",
    "llm_usage": "LLM request and token usage records.",
    "companion_conversations": "Private AI Companion conversations and their messages.",
    "memory_records": "Organizational memory records, chunks, versions and feedback.",
}
_PROTECTED = {"audit_events"}
_MINIMUM_DAYS = {"audit_events": 365}


class RetentionService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.policies = RetentionPolicyRepository(session)
        self.runs = RetentionRunRepository(session)
        self.audit = AuditService(session)

    async def list_policies(self, *, organization_id: str) -> list[RetentionPolicy]:
        return await self.policies.list(organization_id=organization_id, limit=100)

    async def upsert_policy(
        self,
        *,
        organization_id: str,
        data_class: str,
        retention_days: int,
        enabled: bool = True,
        legal_hold: bool = False,
        archive_before_delete: bool = False,
        actor_user_id: str | None = None,
    ) -> RetentionPolicy:
        if data_class not in DATA_CLASSES:
            raise BadRequestError("Unknown retention data class.")
        if retention_days < _MINIMUM_DAYS.get(data_class, 1):
            raise BadRequestError(
                f"{data_class} requires a retention period of at least "
                f"{_MINIMUM_DAYS[data_class]} days."
            )
        policy = await self.policies.get_by_class(
            organization_id=organization_id, data_class=data_class
        )
        if policy is None:
            policy = await self.policies.add(
                RetentionPolicy(
                    organization_id=organization_id,
                    data_class=data_class,
                    retention_days=retention_days,
                    enabled=enabled,
                    legal_hold=legal_hold,
                    archive_before_delete=archive_before_delete,
                    created_by_user_id=actor_user_id,
                )
            )
        else:
            policy.retention_days = retention_days
            policy.enabled = enabled
            policy.legal_hold = legal_hold
            policy.archive_before_delete = archive_before_delete
            await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="retention.policy_updated",
            entity_type="retention_policy",
            entity_id=policy.id,
            actor_user_id=actor_user_id,
            after={
                "data_class": data_class,
                "retention_days": retention_days,
                "legal_hold": legal_hold,
                "archive_before_delete": archive_before_delete,
            },
        )
        return policy

    async def execute(
        self,
        *,
        organization_id: str,
        data_class: str,
        dry_run: bool = True,
        limit: int = 1000,
        actor_user_id: str | None = None,
    ) -> RetentionRun:
        policy = await self.policies.get_by_class(
            organization_id=organization_id, data_class=data_class
        )
        if policy is None:
            raise NotFoundError("No retention policy exists for this data class.")
        if not policy.enabled:
            raise BadRequestError("The retention policy is disabled.")
        run = await self.runs.add(
            RetentionRun(
                organization_id=organization_id,
                data_class=data_class,
                mode="dry_run" if dry_run else "execute",
                status="running",
                cutoff=datetime.now(UTC).replace(tzinfo=None)
                - timedelta(days=policy.retention_days),
                requested_by_user_id=actor_user_id,
                started_at=datetime.now(UTC).replace(tzinfo=None),
            )
        )
        if policy.legal_hold:
            run.status = "skipped_legal_hold"
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
            run.details_json = {"reason": "Legal hold is active; no records were touched."}
            await self.session.flush()
            return run
        if data_class == "application_logs":
            run.status = "skipped_external"
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
            run.details_json = {"reason": "Application logs are rotated by the hosting layer."}
            await self.session.flush()
            return run
        cutoff = run.cutoff
        try:
            count, details = await self._delete_class(
                organization_id=organization_id,
                data_class=data_class,
                cutoff=cutoff,
                limit=limit,
                dry_run=dry_run,
                archive=policy.archive_before_delete,
            )
            run.deleted_count = 0 if dry_run else count
            run.archived_count = count if policy.archive_before_delete and not dry_run else 0
            run.details_json = details
            run.status = "succeeded"
        except Exception as exc:
            run.status = "failed"
            run.error_message = str(exc)[:2000]
            logger.warning(
                "retention_failed",
                extra={"event": "retention_failed", "data_class": data_class},
            )
        finally:
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
            await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="retention.executed" if not dry_run else "retention.dry_run",
            entity_type="retention_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            after={
                "data_class": data_class,
                "deleted": run.deleted_count,
                "dry_run": dry_run,
                "cutoff": cutoff.isoformat() if cutoff else None,
            },
        )
        return run

    async def _delete_class(
        self,
        *,
        organization_id: str,
        data_class: str,
        cutoff: datetime | None,
        limit: int,
        dry_run: bool,
        archive: bool,
    ) -> tuple[int, dict[str, Any]]:
        if cutoff is None:
            raise BadRequestError("The retention cutoff is missing.")
        details: dict[str, Any] = {"dry_run": dry_run, "cutoff": cutoff.isoformat()}
        if data_class == "industrial_telemetry":
            from app.models.industrial import SensorReading

            stmt = (
                select(SensorReading.id)
                .where(
                    SensorReading.organization_id == organization_id,
                    SensorReading.recorded_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "sensor_readings"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(delete(SensorReading).where(SensorReading.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class in {"raw_connector_payloads", "webhook_events"}:
            stmt = (
                select(SourceEvent.id)
                .where(
                    SourceEvent.organization_id == organization_id,
                    SourceEvent.created_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "source_events"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(delete(SourceEvent).where(SourceEvent.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class == "audit_events":
            stmt = (
                select(AuditEvent.id)
                .where(
                    AuditEvent.organization_id == organization_id,
                    AuditEvent.occurred_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "audit_events"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids), "protected": True}
            await self.session.execute(delete(AuditEvent).where(AuditEvent.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids), "protected": True}
        if data_class in {"documents", "temporary_attachments"}:
            stmt = (
                select(Document)
                .where(
                    Document.organization_id == organization_id,
                    Document.created_at < cutoff,
                )
                .limit(limit)
            )
            documents = list((await self.session.execute(stmt)).scalars().all())
            details["record_type"] = "documents"
            if dry_run or not documents:
                return len(documents), {**details, "candidate_count": len(documents)}
            root = Path(self.settings.document_storage_path)
            if not root.is_absolute():
                root = BACKEND_ROOT / root
            for document in documents:
                directory = (root / organization_id / document.id).resolve()
                if root.resolve() in directory.parents and directory.exists():
                    shutil.rmtree(directory, ignore_errors=True)
                await self.session.delete(document)
            return len(documents), {**details, "deleted_count": len(documents)}
        if data_class == "companion_conversations":
            stmt = (
                select(Conversation.id)
                .where(
                    Conversation.organization_id == organization_id,
                    Conversation.metadata_json["surface"].as_string() == "companion",
                    Conversation.updated_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "companion_conversations"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(
                delete(Message).where(
                    Message.organization_id == organization_id,
                    Message.conversation_id.in_(ids),
                )
            )
            await self.session.execute(
                delete(Conversation).where(
                    Conversation.organization_id == organization_id,
                    Conversation.id.in_(ids),
                )
            )
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class == "agent_execution_logs":
            stmt = (
                select(AgentRun.id)
                .where(
                    AgentRun.organization_id == organization_id,
                    AgentRun.created_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "agent_runs"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(delete(AgentRunStep).where(AgentRunStep.run_id.in_(ids)))
            await self.session.execute(delete(AgentRun).where(AgentRun.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class == "synchronization_history":
            stmt = (
                select(ConnectorRun.id)
                .where(
                    ConnectorRun.organization_id == organization_id,
                    ConnectorRun.started_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "connector_runs"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(
                delete(ConnectorDelivery).where(ConnectorDelivery.run_id.in_(ids))
            )
            await self.session.execute(delete(ConnectorRun).where(ConnectorRun.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class == "llm_usage":
            stmt = (
                select(LLMUsageEvent.id)
                .where(
                    LLMUsageEvent.organization_id == organization_id,
                    LLMUsageEvent.created_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "llm_usage_events"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(delete(LLMUsageEvent).where(LLMUsageEvent.id.in_(ids)))
            return len(ids), {**details, "deleted_count": len(ids)}
        if data_class == "memory_records":
            from app.models.memory import MemoryRecord

            stmt = (
                select(MemoryRecord.id)
                .where(
                    MemoryRecord.organization_id == organization_id,
                    MemoryRecord.created_at < cutoff,
                )
                .limit(limit)
            )
            ids = [row[0] for row in (await self.session.execute(stmt)).all()]
            details["record_type"] = "memory_records"
            if dry_run or not ids:
                return len(ids), {**details, "candidate_count": len(ids)}
            await self.session.execute(
                delete(MemoryRecord).where(
                    MemoryRecord.organization_id == organization_id,
                    MemoryRecord.id.in_(ids),
                )
            )
            return len(ids), {**details, "deleted_count": len(ids)}
        raise BadRequestError("This data class does not have a database retention handler.")
