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
    "connector-retry",
    "Retry failed connector deliveries that are due and quarantine exhausted ones.",
)
async def retry_connector_deliveries(context: TaskContext) -> None:
    registry = build_connector_registry()
    async with context.database.session_factory()() as session:
        service = ConnectorIngestionService(
            session, settings=context.settings, registry=registry
        )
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
