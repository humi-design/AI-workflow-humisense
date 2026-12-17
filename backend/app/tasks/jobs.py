"""Concrete scheduled jobs."""

from __future__ import annotations

import logging

from app.connectors.bootstrap import build_connector_registry
from app.services.email import EmailDispatcher
from app.services.ingestion import ConnectorIngestionService
from app.services.work import ApprovalService
from app.tasks.registry import TaskContext, register_task

logger = logging.getLogger(__name__)


@register_task("db-check", "Verify that the MySQL connection is usable.")
async def check_database(context: TaskContext) -> None:
    await context.database.ping()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "db-check"},
    )


@register_task(
    "sync-permissions",
    "Add new permissions and refresh default roles for every organization.",
)
async def sync_permissions(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.permissions import ensure_default_roles

    async with context.database.session_factory()() as session:
        organization_ids = list((await session.execute(select(Organization.id))).scalars())
        for organization_id in organization_ids:
            await ensure_default_roles(session, organization_id=organization_id)
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={
            "event": "task_completed",
            "task": "sync-permissions",
            "organizations": len(organization_ids),
        },
    )


@register_task(
    "connector-retry",
    "Retry failed connector deliveries that are due and quarantine exhausted ones.",
)
async def retry_connector_deliveries(context: TaskContext) -> None:
    registry = build_connector_registry()
    async with context.database.session_factory()() as session:
        service = ConnectorIngestionService(session, settings=context.settings, registry=registry)
        retried = await service.retry_due(limit=200)
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "connector-retry", "retried": retried},
    )


@register_task(
    "email-outbox",
    "Deliver due transactional email jobs and record every delivery attempt.",
)
async def dispatch_email_outbox(context: TaskContext) -> None:
    result = await EmailDispatcher(
        database=context.database, settings=context.settings
    ).process_due()
    context.logger.info(
        "task_completed",
        extra={
            "event": "task_completed",
            "task": "email-outbox",
            "claimed": result.claimed,
            "sent": result.sent,
            "failed": result.failed,
        },
    )


@register_task(
    "approval-expiry",
    "Mark pending approvals past their expiration timestamp as expired.",
)
async def expire_approvals(context: TaskContext) -> None:
    async with context.database.session_factory()() as session:
        expired = await ApprovalService(session).expire_due(limit=500)
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "approval-expiry", "expired": expired},
    )


@register_task("inbox-overdue", "Notify owners about overdue inbox work and tasks.")
async def notify_overdue_inbox(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.enums import TaskStatus, WorkItemStatus
    from app.models.organization import Organization
    from app.models.work import Task, WorkItem
    from app.repositories.base import utcnow
    from app.services.operations import NotificationService

    terminal_task_statuses = {
        TaskStatus.COMPLETED,
        TaskStatus.REJECTED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    }
    terminal_work_statuses = {
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    }
    now = utcnow()
    notified = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        notifications = NotificationService(session)
        for organization_id in organizations:
            work_items = list(
                (
                    await session.execute(
                        select(WorkItem).where(
                            WorkItem.organization_id == organization_id,
                            WorkItem.deleted_at.is_(None),
                            WorkItem.due_at.is_not(None),
                            WorkItem.due_at < now,
                            WorkItem.status.not_in(terminal_work_statuses),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for work_item in work_items:
                await notifications.notify_overdue(
                    organization_id=organization_id,
                    item_type="work_item",
                    item_id=work_item.id,
                    title=work_item.title,
                    due_at=work_item.due_at,
                    assigned_employee_id=work_item.assigned_employee_id,
                    created_by_user_id=work_item.created_by_user_id,
                )
                notified += 1
            tasks = list(
                (
                    await session.execute(
                        select(Task).where(
                            Task.organization_id == organization_id,
                            Task.deleted_at.is_(None),
                            Task.due_at.is_not(None),
                            Task.due_at < now,
                            Task.status.not_in(terminal_task_statuses),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for task in tasks:
                await notifications.notify_overdue(
                    organization_id=organization_id,
                    item_type="task",
                    item_id=task.id,
                    title=task.title,
                    due_at=task.due_at,
                    assigned_employee_id=task.assigned_employee_id,
                    created_by_user_id=task.created_by_user_id,
                )
                notified += 1
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "inbox-overdue", "notified": notified},
    )


@register_task("retention-run", "Apply enabled retention policies in safe batches.")
async def run_retention(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.retention import RetentionService

    if not context.settings.retention_enabled:
        return
    deleted = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            service = RetentionService(session, settings=context.settings)
            for policy in await service.list_policies(organization_id=organization_id):
                if not policy.enabled:
                    continue
                run = await service.execute(
                    organization_id=organization_id,
                    data_class=policy.data_class,
                    dry_run=context.settings.retention_dry_run,
                    limit=1000,
                )
                deleted += run.deleted_count
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "retention-run", "deleted": deleted},
    )


@register_task("alert-evaluate", "Evaluate operational alert rules and queue notifications.")
async def evaluate_alerts(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.alerts import AlertService

    fired = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            fired += len(
                await AlertService(session, settings=context.settings).evaluate(
                    organization_id=organization_id
                )
            )
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "alert-evaluate", "fired": fired},
    )


@register_task(
    "production-alert-evaluate",
    "Evaluate industrial threshold, ML, quality, stale and operational alerts.",
)
async def evaluate_production_alerts(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.production import ProductionIntelligenceService

    if not context.settings.production_enabled:
        return
    fired = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            service = ProductionIntelligenceService(session, settings=context.settings)
            fired += len(await service.evaluate_alerts(organization_id=organization_id))
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "production-alert-evaluate", "fired": fired},
    )


@register_task("provider-health", "Test configured LLM providers and record their state.")
async def provider_health(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.llm_gateway import LLMProviderService

    checked = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            service = LLMProviderService(session, settings=context.settings)
            for provider in await service.list(organization_id=organization_id):
                await service.test(organization_id=organization_id, provider_id=provider["id"])
                checked += 1
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "provider-health", "checked": checked},
    )


@register_task(
    "ml-anomaly-scan", "Score recent readings with active ML models and record anomalies."
)
async def scan_ml_anomalies(context: TaskContext) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.ml.pipeline import MLService
    from app.models.enums import AnomalySeverity, AnomalyStatus
    from app.models.industrial import Anomaly, SensorReading
    from app.models.platform import MLModel

    detected = 0
    async with context.database.session_factory()() as session:
        models = list(
            (await session.execute(select(MLModel).where(MLModel.status == "active")))
            .scalars()
            .all()
        )
        for model in models:
            tag_id = (model.metadata_json or {}).get("tag_id")
            if not tag_id:
                continue
            since = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1)
            readings = list(
                (
                    await session.execute(
                        select(SensorReading)
                        .where(
                            SensorReading.organization_id == model.organization_id,
                            SensorReading.tag_id == tag_id,
                            SensorReading.recorded_at >= since,
                        )
                        .order_by(SensorReading.recorded_at.desc())
                        .limit(200)
                    )
                )
                .scalars()
                .all()
            )
            values = [row.value_float for row in reversed(readings) if row.value_float is not None]
            if not values:
                continue
            prediction = await MLService(session).predict(
                organization_id=model.organization_id,
                model_id=model.id,
                values=values,
                tag_id=tag_id,
            )
            if not (prediction.prediction_json or {}).get("is_anomaly"):
                continue
            duplicate = (
                await session.execute(
                    select(Anomaly.id).where(
                        Anomaly.organization_id == model.organization_id,
                        Anomaly.tag_id == tag_id,
                        Anomaly.status == AnomalyStatus.OPEN,
                        Anomaly.detected_at >= since,
                    )
                )
            ).scalar_one_or_none()
            if duplicate:
                continue
            session.add(
                Anomaly(
                    organization_id=model.organization_id,
                    tag_id=tag_id,
                    anomaly_type="statistical_outlier",
                    severity=AnomalySeverity.MEDIUM,
                    score=prediction.score,
                    detected_at=datetime.now(UTC).replace(tzinfo=None),
                    status=AnomalyStatus.OPEN,
                    description=(
                        "Statistical outlier detected. Investigate evidence before "
                        "concluding a machine fault."
                    ),
                    metadata_json={
                        "ml_model_id": model.id,
                        "ml_model_version": model.version,
                        "ml_prediction_id": prediction.id,
                        "validation_status": prediction.validation_status,
                        "simulated": False,
                    },
                )
            )
            detected += 1
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "ml-anomaly-scan", "detected": detected},
    )


@register_task("canary-sync", "Synchronize due Canary historian connections.")
async def sync_canary_connections(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.canary import CanaryService

    synced = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            synced += await CanaryService(session, settings=context.settings).sync_due(
                organization_id=organization_id, limit=20
            )
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "canary-sync", "synced": synced},
    )


@register_task("canary-live-poll", "Poll active Canary live-data contexts.")
async def poll_canary_live_data(context: TaskContext) -> None:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.canary import CanaryService

    polled = 0
    async with context.database.session_factory()() as session:
        organizations = list((await session.execute(select(Organization.id))).scalars().all())
        for organization_id in organizations:
            polled += await CanaryService(session, settings=context.settings).poll_live_due(
                organization_id=organization_id, limit=20
            )
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "canary-live-poll", "polled": polled},
    )


@register_task("ml-training", "Execute queued Layer 06 training jobs in bounded batches.")
async def run_ml_training(context: TaskContext) -> None:
    from app.ml.training import TrainingService

    async with context.database.session_factory()() as session:
        completed = await TrainingService(session, context.settings).run_queued(limit=20)
        await session.commit()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "ml-training", "completed": completed},
    )
