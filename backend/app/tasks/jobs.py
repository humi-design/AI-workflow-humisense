"""Concrete scheduled jobs."""

from __future__ import annotations

import logging

from app.tasks.registry import TaskContext, register_task

logger = logging.getLogger(__name__)


@register_task("db-check", "Verify that the MySQL connection is usable.")
async def check_database(context: TaskContext) -> None:
    await context.database.ping()
    context.logger.info(
        "task_completed",
        extra={"event": "task_completed", "task": "db-check"},
    )
