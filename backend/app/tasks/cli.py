"""Cron entrypoint for scheduled tasks.

Examples:
    python -m app.tasks.cli list
    python -m app.tasks.cli run db-check
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.database.session import Database
from app.tasks import jobs  # noqa: F401 - registers jobs
from app.tasks.registry import TaskContext, get_task, list_tasks

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="humisense-tasks", description="Humisense task runner")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list", help="List registered tasks")
    run_parser = subparsers.add_parser("run", help="Run a registered task")
    run_parser.add_argument("name", help="Task name")
    return parser


async def _execute(name: str, settings: Settings) -> int:
    task = get_task(name)
    if task is None:
        logger.error("unknown_task", extra={"event": "unknown_task", "task": name})
        return 2
    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    context = TaskContext(settings=settings, database=database, logger=logging.getLogger("tasks"))
    try:
        await task.handler(context)
        return 0
    except Exception:
        logger.exception("task_failed", extra={"event": "task_failed", "task": name})
        return 1
    finally:
        await database.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings)
    if args.command == "list":
        for task in list_tasks():
            print(f"{task.name}\t{task.description}")
        return 0
    return asyncio.run(_execute(args.name, settings))


if __name__ == "__main__":
    sys.exit(main())
