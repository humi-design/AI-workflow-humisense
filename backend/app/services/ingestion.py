"""Connector ingestion pipeline.

The pipeline is shared by every connector: normalize, validate, deduplicate,
persist a source event, optionally create a work item, and record delivery
outcomes. Invalid records go to quarantine; transient failures are retried with
exponential backoff.
"""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import (
    ConnectorContext,
    ConnectorDefinition,
    ConnectorRegistry,
    RawRecord,
    ValidationResult,
)
from app.connectors.bootstrap import build_connector_registry
from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.models.enums import (
    ActorType,
    ConnectorDeliveryStatus,
    ConnectorHealthStatus,
    ConnectorQuarantineStatus,
    ConnectorRunStatus,
    ConnectorRunType,
    ConnectorStatus,
)
from app.models.ingestion import ConnectorDelivery, ConnectorQuarantine, ConnectorRun
from app.models.integration import Connector
from app.repositories.base import utcnow
from app.repositories.ingestion import (
    ConnectorDeliveryRepository,
    ConnectorQuarantineRepository,
    ConnectorRunRepository,
)
from app.repositories.integration import SourceEventRepository
from app.schemas.connectors import ConnectorHealthRead, ConnectorIngestResult
from app.schemas.integration import SourceEventWorkItemCreate
from app.services.connectors import ConnectorService
from app.services.operations import AuditService
from app.services.work import WorkItemService


class DeliveryOutcome(StrEnum):
    INGESTED = "ingested"
    DUPLICATE = "duplicate"
    QUARANTINED = "quarantined"
    FAILED = "failed"


class ConnectorIngestionService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        registry: ConnectorRegistry | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.registry = registry or build_connector_registry()
        self.connectors = ConnectorService(
            session, settings=self.settings, registry=self.registry
        )
        self.runs = ConnectorRunRepository(session)
        self.deliveries = ConnectorDeliveryRepository(session)
        self.quarantines = ConnectorQuarantineRepository(session)
        self.events = SourceEventRepository(session)
        self.work_items = WorkItemService(session)
        self.audit = AuditService(session)

    async def ingest_records(
        self,
        *,
        connector: Connector,
        definition: ConnectorDefinition,
        records: list[RawRecord],
        run_type: ConnectorRunType,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> ConnectorIngestResult:
        if not records:
            raise BadRequestError("The connector delivered no records.")
        context = self.connectors.build_context(connector)
        run = await self.runs.create(
            organization_id=connector.organization_id,
            connector_id=connector.id,
            run_type=run_type,
            metadata_json={"actor_user_id": actor_user_id},
        )
        counts = {
            "received": 0,
            "valid": 0,
            "ingested": 0,
            "duplicate": 0,
            "quarantined": 0,
            "failed": 0,
        }
        for raw in records:
            counts["received"] += 1
            identity = definition.delivery_identity(context, raw)
            existing = await self.deliveries.get_by_key(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                delivery_key=identity.delivery_key,
            )
            if existing is not None:
                counts["duplicate"] += 1
                continue
            delivery = await self.deliveries.create(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                run_id=run.id,
                delivery_key=identity.delivery_key,
                source=identity.source,
                source_record_id=identity.source_record_id,
                event_type=identity.event_type,
                checksum=identity.checksum,
                payload=raw.payload,
            )
            outcome, validation = await self._process_delivery(
                connector=connector,
                definition=definition,
                context=context,
                delivery=delivery,
                raw=raw,
                run=run,
            )
            if validation is not None and validation.valid:
                counts["valid"] += 1
            if outcome is DeliveryOutcome.INGESTED:
                counts["ingested"] += 1
            elif outcome is DeliveryOutcome.DUPLICATE:
                counts["duplicate"] += 1
            elif outcome is DeliveryOutcome.QUARANTINED:
                counts["quarantined"] += 1
            else:
                counts["failed"] += 1
        return await self._finalize_run(
            connector=connector,
            run=run,
            counts=counts,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )

    async def _process_delivery(
        self,
        *,
        connector: Connector,
        definition: ConnectorDefinition,
        context: ConnectorContext,
        delivery: ConnectorDelivery,
        raw: RawRecord,
        run: ConnectorRun | None,
    ) -> tuple[DeliveryOutcome, ValidationResult | None]:
        delivery.attempts += 1
        try:
            normalized = definition.normalize(context, raw)
            validation = definition.validate(context, normalized)
        except (ValueError, ValidationError) as exc:
            await self._quarantine(
                connector=connector,
                delivery=delivery,
                run=run,
                code="normalization_error",
                message=str(exc)[:1000],
            )
            return DeliveryOutcome.QUARANTINED, None
        except Exception as exc:
            await definition.report_error(context, exc)
            return await self._fail(
                connector=connector, delivery=delivery, run=run, error=exc
            ), None
        if not validation.valid:
            await self._quarantine(
                connector=connector,
                delivery=delivery,
                run=run,
                code="validation_error",
                message="; ".join(validation.errors)[:1000],
            )
            return DeliveryOutcome.QUARANTINED, validation

        existing_event = await self.events.get_by_identity(
            organization_id=connector.organization_id,
            source=normalized.source,
            source_record_id=normalized.source_record_id,
            event_type=normalized.event_type,
        )
        if existing_event is not None:
            delivery.status = ConnectorDeliveryStatus.DUPLICATE
            delivery.source_event_id = existing_event.id
            delivery.processed_at = utcnow()
            await self.session.flush()
            return DeliveryOutcome.DUPLICATE, validation

        try:
            event = await self.events.create(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                source=normalized.source,
                source_record_id=normalized.source_record_id,
                event_type=normalized.event_type,
                occurred_at=normalized.occurred_at,
                payload=normalized.payload,
                checksum=normalized.checksum,
                metadata_json={"connector_id": connector.id, "delivery_id": delivery.id},
            )
        except ConflictError:
            existing_event = await self.events.get_by_identity(
                organization_id=connector.organization_id,
                source=normalized.source,
                source_record_id=normalized.source_record_id,
                event_type=normalized.event_type,
            )
            delivery.status = ConnectorDeliveryStatus.DUPLICATE
            delivery.source_event_id = existing_event.id if existing_event else None
            delivery.processed_at = utcnow()
            await self.session.flush()
            return DeliveryOutcome.DUPLICATE, validation

        config = definition.config_model.model_validate(context.config)
        if config.create_work_items:
            await self.work_items.create_from_event(
                organization_id=connector.organization_id,
                event=event,
                payload=SourceEventWorkItemCreate(
                    title=normalized.title,
                    description=normalized.description,
                    sender_name=normalized.sender_name,
                    sender_email=normalized.sender_email,
                    priority=normalized.priority,
                    category=normalized.category,
                ),
            )
        else:
            await self.events.mark_processed(event)

        delivery.status = ConnectorDeliveryStatus.INGESTED
        delivery.source_event_id = event.id
        delivery.processed_at = utcnow()
        delivery.last_error = None
        delivery.next_retry_at = None
        await self.session.flush()
        return DeliveryOutcome.INGESTED, validation

    async def _fail(
        self,
        *,
        connector: Connector,
        delivery: ConnectorDelivery,
        run: ConnectorRun | None,
        error: Exception,
    ) -> DeliveryOutcome:
        config = self.definition_config(connector)
        message = f"{type(error).__name__}: {error}"[:1000]
        if delivery.attempts >= config.max_attempts:
            await self._quarantine(
                connector=connector,
                delivery=delivery,
                run=run,
                code="retry_exhausted",
                message=message,
            )
            return DeliveryOutcome.QUARANTINED
        delivery.status = ConnectorDeliveryStatus.FAILED
        delivery.last_error = message
        delivery.next_retry_at = utcnow() + timedelta(
            seconds=config.retry_backoff_seconds * (2 ** (delivery.attempts - 1))
        )
        await self.session.flush()
        return DeliveryOutcome.FAILED

    async def _quarantine(
        self,
        *,
        connector: Connector,
        delivery: ConnectorDelivery,
        run: ConnectorRun | None,
        code: str,
        message: str,
    ) -> ConnectorQuarantine:
        delivery.status = ConnectorDeliveryStatus.QUARANTINED
        delivery.last_error = message
        delivery.next_retry_at = None
        delivery.processed_at = utcnow()
        quarantine = await self.quarantines.get_by_delivery(
            organization_id=connector.organization_id, delivery_id=delivery.id
        )
        if quarantine is None:
            quarantine = await self.quarantines.create(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                delivery_id=delivery.id,
                run_id=run.id if run else None,
                error_code=code,
                error_message=message,
                payload=delivery.payload,
                attempts=delivery.attempts,
            )
        else:
            quarantine.status = ConnectorQuarantineStatus.OPEN
            quarantine.error_code = code
            quarantine.error_message = message
            quarantine.attempts = delivery.attempts
            quarantine.resolved_at = None
            await self.session.flush()
        return quarantine

    def definition_config(self, connector: Connector):
        definition = self.connectors.definition_for(connector)
        return definition.config_model.model_validate(connector.config)

    async def _finalize_run(
        self,
        *,
        connector: Connector,
        run: ConnectorRun,
        counts: dict[str, int],
        actor_user_id: str | None,
        request_id: str | None,
    ) -> ConnectorIngestResult:
        run.records_received = counts["received"]
        run.records_valid = counts["valid"]
        run.records_ingested = counts["ingested"]
        run.records_duplicate = counts["duplicate"]
        run.records_quarantined = counts["quarantined"]
        run.records_failed = counts["failed"]
        run.completed_at = utcnow()
        if counts["quarantined"] == 0 and counts["failed"] == 0 and (
            counts["ingested"] > 0 or counts["duplicate"] > 0
        ):
            run.status = ConnectorRunStatus.SUCCEEDED
        elif counts["ingested"] > 0 or counts["duplicate"] > 0:
            run.status = ConnectorRunStatus.PARTIAL
        else:
            run.status = ConnectorRunStatus.FAILED
        if run.status is ConnectorRunStatus.FAILED:
            run.error_message = (
                f"{counts['quarantined']} quarantined, {counts['failed']} failed"
            )

        if run.status is ConnectorRunStatus.SUCCEEDED:
            connector.status = ConnectorStatus.ACTIVE
            connector.last_synced_at = run.completed_at
            connector.last_error = None
            connector.last_error_at = None
            connector.consecutive_failures = 0
        else:
            connector.last_error = (
                f"Run finished with {counts['quarantined']} quarantined and "
                f"{counts['failed']} failed records."
            )
            connector.last_error_at = run.completed_at
            connector.consecutive_failures += 1
            if counts["ingested"] == 0 and counts["duplicate"] == 0:
                connector.status = ConnectorStatus.ERROR
        connector.last_health_check_at = utcnow()
        await self.session.flush()

        await self.audit.record(
            organization_id=connector.organization_id,
            action="connector.run.completed",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={
                "run_id": run.id,
                "status": run.status.value,
                "received": counts["received"],
                "ingested": counts["ingested"],
                "duplicate": counts["duplicate"],
                "quarantined": counts["quarantined"],
                "failed": counts["failed"],
            },
            request_id=request_id,
        )
        return ConnectorIngestResult(
            run_id=run.id,
            connector_id=connector.id,
            status=run.status,
            records_received=counts["received"],
            records_valid=counts["valid"],
            records_ingested=counts["ingested"],
            records_duplicate=counts["duplicate"],
            records_quarantined=counts["quarantined"],
            records_failed=counts["failed"],
        )

    async def retry_quarantine(
        self,
        *,
        organization_id: str,
        connector_id: str,
        quarantine_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> ConnectorIngestResult:
        connector = await self.connectors.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        quarantine = await self.quarantines.get(
            organization_id=organization_id, entity_id=quarantine_id
        )
        if quarantine is None or quarantine.connector_id != connector_id:
            raise NotFoundError("The quarantined delivery was not found.")
        if quarantine.status in {
            ConnectorQuarantineStatus.RESOLVED,
            ConnectorQuarantineStatus.DISCARDED,
        }:
            raise BadRequestError("This quarantined delivery is already closed.")
        delivery = await self.deliveries.get(
            organization_id=organization_id, entity_id=quarantine.delivery_id
        )
        if delivery is None:
            raise NotFoundError("The quarantined delivery was not found.")
        definition = self.connectors.definition_for(connector)
        context = self.connectors.build_context(connector)
        run = await self.runs.create(
            organization_id=organization_id,
            connector_id=connector_id,
            run_type=ConnectorRunType.RETRY,
            metadata_json={"quarantine_id": quarantine.id},
        )
        quarantine.status = ConnectorQuarantineStatus.RETRYING
        await self.session.flush()
        raw = RawRecord(
            payload=delivery.payload,
            source=delivery.source,
            source_record_id=delivery.source_record_id,
            event_type=delivery.event_type,
        )
        outcome, validation = await self._process_delivery(
            connector=connector,
            definition=definition,
            context=context,
            delivery=delivery,
            raw=raw,
            run=run,
        )
        if outcome is DeliveryOutcome.INGESTED:
            quarantine.status = ConnectorQuarantineStatus.RESOLVED
            quarantine.resolved_at = utcnow()
            quarantine.resolution_note = "Replayed successfully."
        else:
            quarantine.status = ConnectorQuarantineStatus.OPEN
            quarantine.attempts = delivery.attempts
        counts = {
            "received": 1,
            "valid": 1 if validation and validation.valid else 0,
            "ingested": 1 if outcome is DeliveryOutcome.INGESTED else 0,
            "duplicate": 1 if outcome is DeliveryOutcome.DUPLICATE else 0,
            "quarantined": 1 if outcome is DeliveryOutcome.QUARANTINED else 0,
            "failed": 1 if outcome is DeliveryOutcome.FAILED else 0,
        }
        return await self._finalize_run(
            connector=connector,
            run=run,
            counts=counts,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )

    async def discard_quarantine(
        self,
        *,
        organization_id: str,
        connector_id: str,
        quarantine_id: str,
        note: str | None = None,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> ConnectorQuarantine:
        quarantine = await self.quarantines.get(
            organization_id=organization_id, entity_id=quarantine_id
        )
        if quarantine is None or quarantine.connector_id != connector_id:
            raise NotFoundError("The quarantined delivery was not found.")
        quarantine.status = ConnectorQuarantineStatus.DISCARDED
        quarantine.resolved_at = utcnow()
        quarantine.resolution_note = note
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="connector.quarantine_discarded",
            entity_type="connector",
            entity_id=connector_id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"quarantine_id": quarantine.id},
            request_id=request_id,
        )
        return quarantine

    async def retry_due(self, *, limit: int = 100) -> int:
        due = await self.deliveries.list_due_retry(limit=limit)
        retried = 0
        for delivery in due:
            connector = await self.connectors.get_connector(
                organization_id=delivery.organization_id,
                connector_id=delivery.connector_id,
            )
            definition = self.connectors.definition_for(connector)
            context = self.connectors.build_context(connector)
            run = await self.runs.create(
                organization_id=delivery.organization_id,
                connector_id=delivery.connector_id,
                run_type=ConnectorRunType.RETRY,
                metadata_json={"delivery_id": delivery.id},
            )
            raw = RawRecord(
                payload=delivery.payload,
                source=delivery.source,
                source_record_id=delivery.source_record_id,
                event_type=delivery.event_type,
            )
            outcome, validation = await self._process_delivery(
                connector=connector,
                definition=definition,
                context=context,
                delivery=delivery,
                raw=raw,
                run=run,
            )
            counts = {
                "received": 1,
                "valid": 1 if validation and validation.valid else 0,
                "ingested": 1 if outcome is DeliveryOutcome.INGESTED else 0,
                "duplicate": 1 if outcome is DeliveryOutcome.DUPLICATE else 0,
                "quarantined": 1 if outcome is DeliveryOutcome.QUARANTINED else 0,
                "failed": 1 if outcome is DeliveryOutcome.FAILED else 0,
            }
            await self._finalize_run(
                connector=connector,
                run=run,
                counts=counts,
                actor_user_id=None,
                request_id=None,
            )
            retried += 1
        return retried

    async def health(self, *, connector: Connector) -> ConnectorHealthRead:
        definition = self.connectors.definition_for(connector)
        last_run = await self.runs.latest_for_connector(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        last_success = await self.runs.last_success(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        open_quarantine = await self.quarantines.count_open(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        if not definition.operational:
            status = ConnectorHealthStatus.NOT_CONFIGURED
            detail = definition.status_note
        elif not connector.is_active or connector.status is ConnectorStatus.INACTIVE:
            status = ConnectorHealthStatus.INACTIVE
            detail = "Connector is disconnected."
        elif connector.status is ConnectorStatus.ERROR:
            status = ConnectorHealthStatus.ERROR
            detail = connector.last_error or "The last connector run failed."
        elif open_quarantine > 0:
            status = ConnectorHealthStatus.DEGRADED
            detail = f"{open_quarantine} record(s) are quarantined."
        elif last_run is not None and last_run.status is ConnectorRunStatus.FAILED:
            status = ConnectorHealthStatus.ERROR
            detail = last_run.error_message or "The last run failed."
        elif last_success is not None:
            status = ConnectorHealthStatus.HEALTHY
            detail = "The connector is delivering records."
        else:
            status = ConnectorHealthStatus.UNKNOWN
            detail = "No ingestion run has completed yet."
        connector.last_health_check_at = utcnow()
        await self.session.flush()
        return ConnectorHealthRead(
            connector_id=connector.id,
            status=status,
            operational=definition.operational,
            detail=detail,
            last_run_at=last_run.started_at if last_run else None,
            last_success_at=last_success.completed_at if last_success else None,
            consecutive_failures=connector.consecutive_failures,
            open_quarantine=open_quarantine,
            last_error=connector.last_error,
            last_error_at=connector.last_error_at,
        )
