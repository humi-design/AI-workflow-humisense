"""Operational alert rules and delivery through the durable email outbox."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.core.metrics import METRICS
from app.models.enums import ConnectorRunStatus
from app.models.industrial import Anomaly
from app.models.ingestion import ConnectorRun
from app.models.platform import AgentRun, AlertEvent, AlertRule, MLPrediction, TaskRun
from app.models.work import Task
from app.repositories.platform import AlertEventRepository, AlertRuleRepository
from app.services.email import EmailService
from app.services.operations import AuditService

logger = logging.getLogger(__name__)

CONDITIONS = {
    "connector_failures",
    "stale_connector_sync",
    "ml_anomalies",
    "agent_failures",
    "open_anomalies",
    "task_backlog",
    "stale_scheduled_jobs",
}


class AlertService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.rules = AlertRuleRepository(session)
        self.events = AlertEventRepository(session)
        self.audit = AuditService(session)

    async def list_rules(self, *, organization_id: str) -> list[AlertRule]:
        return await self.rules.list(organization_id=organization_id, limit=100)

    async def create_rule(
        self, *, organization_id: str, payload: Any, actor_user_id: str
    ) -> AlertRule:
        if payload.condition_type not in CONDITIONS:
            raise BadRequestError("Unknown alert condition type.")
        if await self.rules.get_by_key(organization_id=organization_id, key=payload.key):
            raise BadRequestError("An alert rule with this key already exists.")
        rule = await self.rules.add(
            AlertRule(
                organization_id=organization_id,
                key=payload.key,
                name=payload.name,
                condition_type=payload.condition_type,
                threshold=payload.threshold,
                window_minutes=payload.window_minutes,
                severity=payload.severity,
                channel=payload.channel,
                recipients=payload.recipients,
                enabled=payload.enabled,
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="alert.rule_created",
            entity_type="alert_rule",
            entity_id=rule.id,
            actor_user_id=actor_user_id,
            after={"key": rule.key, "condition": rule.condition_type},
        )
        return rule

    async def list_events(self, *, organization_id: str, limit: int = 100) -> list[AlertEvent]:
        return await self.events.list(organization_id=organization_id, limit=limit)

    async def acknowledge(
        self, *, organization_id: str, event_id: str, actor_user_id: str
    ) -> AlertEvent:
        event = await self.events.get(organization_id=organization_id, entity_id=event_id)
        if event is None:
            raise NotFoundError("The alert event was not found.")
        if event.status != "open":
            raise BadRequestError("The alert event is already closed.")
        event.status = "acknowledged"
        event.acknowledged_at = datetime.now(UTC).replace(tzinfo=None)
        event.acknowledged_by_user_id = actor_user_id
        await self.session.flush()
        return event

    async def evaluate(self, *, organization_id: str) -> list[AlertEvent]:
        now = datetime.now(UTC).replace(tzinfo=None)
        fired: list[AlertEvent] = []
        for rule in await self.rules.list(organization_id=organization_id, limit=100):
            if not rule.enabled:
                continue
            window_start = now - timedelta(minutes=rule.window_minutes)
            duplicate = (
                await self.session.execute(
                    select(AlertEvent.id).where(
                        AlertEvent.organization_id == organization_id,
                        AlertEvent.rule_id == rule.id,
                        AlertEvent.triggered_at >= window_start,
                    )
                )
            ).scalar_one_or_none()
            if duplicate:
                continue
            triggered, detail = await self._evaluate_rule(
                organization_id=organization_id, rule=rule, window_start=window_start, now=now
            )
            if not triggered:
                continue
            event = await self.events.add(
                AlertEvent(
                    organization_id=organization_id,
                    rule_id=rule.id,
                    severity=rule.severity,
                    title=f"{rule.name} triggered",
                    body=detail,
                    status="open",
                    triggered_at=now,
                    metadata_json={
                        "condition": rule.condition_type,
                        "window_minutes": rule.window_minutes,
                    },
                )
            )
            rule.last_triggered_at = now
            METRICS.increment("humisense_alerts_fired_total", {"severity": rule.severity})
            if (
                rule.channel == "email"
                and rule.recipients
                and self.settings.security_alert_email_enabled
            ):
                for recipient in rule.recipients[:20]:
                    await EmailService(self.session, settings=self.settings).enqueue(
                        template="security_alert",
                        recipient_email=recipient,
                        context={
                            "event_type": rule.condition_type,
                            "organization_name": organization_id,
                        },
                        idempotency_key=(
                            f"alert:{rule.id}:"
                            f"{int(now.timestamp() // (rule.window_minutes * 60))}:{recipient}"
                        ),
                        organization_id=organization_id,
                    )
            fired.append(event)
        await self.session.flush()
        return fired

    async def _evaluate_rule(
        self,
        *,
        organization_id: str,
        rule: AlertRule,
        window_start: datetime,
        now: datetime,
    ) -> tuple[bool, str]:
        threshold = rule.threshold if rule.threshold is not None else 1
        if rule.condition_type == "connector_failures":
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(ConnectorRun)
                    .where(
                        ConnectorRun.organization_id == organization_id,
                        ConnectorRun.status == ConnectorRunStatus.FAILED,
                        ConnectorRun.started_at >= window_start,
                    )
                )
            ).scalar_one()
            return (
                count >= threshold,
                f"{count} connector run(s) failed in the last {rule.window_minutes} minutes.",
            )
        if rule.condition_type == "stale_connector_sync":
            latest = (
                await self.session.execute(
                    select(func.max(ConnectorRun.completed_at)).where(
                        ConnectorRun.organization_id == organization_id,
                        ConnectorRun.status == ConnectorRunStatus.SUCCEEDED,
                    )
                )
            ).scalar_one()
            stale = latest is None or latest < now - timedelta(minutes=threshold)
            return stale, f"Last successful connector sync: {latest or 'never'}."
        if rule.condition_type == "ml_anomalies":
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(MLPrediction)
                    .where(
                        MLPrediction.organization_id == organization_id,
                        MLPrediction.score >= threshold,
                        MLPrediction.created_at >= window_start,
                    )
                )
            ).scalar_one()
            return count >= 1, f"{count} ML prediction(s) exceeded the anomaly score threshold."
        if rule.condition_type == "agent_failures":
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(AgentRun)
                    .where(
                        AgentRun.organization_id == organization_id,
                        AgentRun.status == "failed",
                        AgentRun.created_at >= window_start,
                    )
                )
            ).scalar_one()
            return count >= threshold, f"{count} agent run(s) failed."
        if rule.condition_type == "open_anomalies":
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(Anomaly)
                    .where(
                        Anomaly.organization_id == organization_id,
                        Anomaly.status == "open",
                    )
                )
            ).scalar_one()
            return count >= threshold, f"{count} open industrial anomalies."
        if rule.condition_type == "task_backlog":
            count = (
                await self.session.execute(
                    select(func.count())
                    .select_from(Task)
                    .where(
                        Task.organization_id == organization_id,
                        Task.status.in_(["new", "classified", "assigned", "employee_required"]),
                        Task.deleted_at.is_(None),
                    )
                )
            ).scalar_one()
            return count >= threshold, f"{count} task(s) are waiting for human action."
        if rule.condition_type == "stale_scheduled_jobs":
            latest = (
                await self.session.execute(
                    select(func.max(TaskRun.completed_at)).where(TaskRun.status == "succeeded")
                )
            ).scalar_one()
            stale = latest is None or latest < now - timedelta(minutes=threshold)
            return stale, f"Last successful scheduled task: {latest or 'never'}."
        return False, ""
