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
    platform_parser = subparsers.add_parser(
        "platform-admin", help="Explicitly provision platform administrators"
    )
    platform_parser.add_argument("action", choices=["grant", "revoke", "list"])
    platform_parser.add_argument("email", nargs="?")
    limits_parser = subparsers.add_parser(
        "rate-limits", help="Inspect or clear authentication abuse buckets"
    )
    limits_parser.add_argument("action", choices=["clear"])
    limits_parser.add_argument("--scope", default="register-ip")
    demo_parser = subparsers.add_parser(
        "seed-demo", help="Create the clearly labelled local demo tenant"
    )
    demo_parser.add_argument(
        "--reset", action="store_true", help="Delete and reseed the demo tenant"
    )
    return parser


async def _platform_admin(action: str, email: str | None, settings: Settings) -> int:
    from app.repositories.user import UserRepository

    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    try:
        async with database.session_factory()() as session:
            repo = UserRepository(session)
            if action == "list":
                users = await repo.list_platform_admins()
                for user in users:
                    print(f"{user.email}\t{user.id}")
                return 0
            if not email:
                print("email is required for grant/revoke", file=sys.stderr)
                return 2
            user = await repo.get_by_email_global(email)
            if user is None:
                print("user not found", file=sys.stderr)
                return 1
            user.is_superuser = action == "grant"
            await session.commit()
            print(f"{user.email}\tplatform_admin={user.is_superuser}")
            return 0
    finally:
        await database.dispose()


async def _rate_limits(action: str, scope: str, settings: Settings) -> int:
    from sqlalchemy import delete

    from app.models.security import RateLimitBucket

    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    try:
        async with database.session_factory()() as session:
            if action == "clear":
                await session.execute(
                    delete(RateLimitBucket).where(RateLimitBucket.action == scope)
                )
                await session.commit()
                print(f"cleared rate-limit buckets for {scope}")
            return 0
    finally:
        await database.dispose()


async def _seed_demo(reset: bool, settings: Settings) -> int:
    from app.demo import DEMO_PASSWORD, DEMO_SLUG, seed_demo

    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    try:
        async with database.session_factory()() as session:
            organization_id = await seed_demo(session, settings=settings, reset=reset)
        print(f"demo organization: {DEMO_SLUG} ({organization_id})")
        print("demo login: owner@humisense.demo")
        print(f"demo password: {DEMO_PASSWORD}")
        print("all demo records are labelled SIMULATED")
        return 0
    except Exception:
        logger.exception("demo_seed_failed")
        return 1
    finally:
        await database.dispose()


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
    from datetime import UTC, datetime

    from app.models.platform import TaskRun

    started = datetime.now(UTC).replace(tzinfo=None)
    async with database.session_factory()() as session:
        run = TaskRun(task_name=name, status="running", started_at=started)
        session.add(run)
        await session.commit()
        run_id = run.id
    try:
        await task.handler(context)
        async with database.session_factory()() as session:
            record = await session.get(TaskRun, run_id)
            if record is not None:
                record.status = "succeeded"
                record.completed_at = datetime.now(UTC).replace(tzinfo=None)
                await session.commit()
        return 0
    except Exception as exc:
        async with database.session_factory()() as session:
            record = await session.get(TaskRun, run_id)
            if record is not None:
                record.status = "failed"
                record.completed_at = datetime.now(UTC).replace(tzinfo=None)
                record.error_message = str(exc)[:2000]
                await session.commit()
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
    if args.command == "platform-admin":
        return asyncio.run(_platform_admin(args.action, args.email, settings))
    if args.command == "rate-limits":
        return asyncio.run(_rate_limits(args.action, args.scope, settings))
    if args.command == "seed-demo":
        return asyncio.run(_seed_demo(args.reset, settings))
    return asyncio.run(_execute(args.name, settings))


if __name__ == "__main__":
    sys.exit(main())
