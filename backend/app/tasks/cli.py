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
    run_parser.add_argument(
        "--retries",
        type=int,
        default=0,
        help="Retry transient failures this many times (default: 0)",
    )
    run_parser.add_argument(
        "--retry-delay",
        type=float,
        default=5.0,
        help="Initial retry delay in seconds; doubles per attempt (default: 5)",
    )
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
    canary_parser = subparsers.add_parser(
        "seed-canary", help="Create and sync a clearly labelled simulated Canary connection"
    )
    canary_parser.add_argument(
        "--scenario",
        default="mixed",
        choices=["normal", "drift", "missing", "poor_quality", "outlier", "mixed"],
    )
    canary_parser.add_argument("--history-hours", type=int, default=6)
    subparsers.add_parser(
        "sync-permissions",
        help="Add new permissions and refresh default roles for every organization",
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


async def _sync_permissions(settings: Settings) -> int:
    from sqlalchemy import select

    from app.models.organization import Organization
    from app.services.permissions import ensure_default_roles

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
            organization_ids = list((await session.execute(select(Organization.id))).scalars())
            for organization_id in organization_ids:
                await ensure_default_roles(session, organization_id=organization_id)
            await session.commit()
        print(f"refreshed default roles for {len(organization_ids)} organization(s)")
        return 0
    except Exception:
        logger.exception("permission_sync_failed")
        return 1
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


async def _seed_canary(scenario: str, history_hours: int, settings: Settings) -> int:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.demo import DEMO_SLUG, seed_demo
    from app.models.integration import Connector
    from app.models.organization import Organization
    from app.schemas.canary import CanaryConnectionCreate, CanaryTagSelection
    from app.services.canary import CanaryService

    if settings.environment == "production":
        print("seed-canary is disabled in production", file=sys.stderr)
        return 1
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
            organization = (
                await session.execute(select(Organization).where(Organization.slug == DEMO_SLUG))
            ).scalar_one_or_none()
            if organization is None:
                organization_id = await seed_demo(session, settings=settings)
                await session.commit()
            else:
                organization_id = organization.id
            existing = (
                await session.execute(
                    select(Connector).where(
                        Connector.organization_id == organization_id,
                        Connector.name == "Canary Demo Historian",
                    )
                )
            ).scalar_one_or_none()
            service = CanaryService(session, settings=settings)
            if existing is None:
                connection = await service.create_connection(
                    organization_id=organization_id,
                    payload=CanaryConnectionCreate(
                        name="Canary Demo Historian",
                        description="SIMULATED Canary Views API connection for local verification.",
                        site_id="humisense-demo",
                        view="Humisense Demo Plant",
                        path="HumisenseDemo",
                        auth_method="anonymous",
                        historical_window_hours=max(1, history_hours),
                        live_enabled=True,
                        simulation=True,
                        simulation_scenario=scenario,
                    ),
                )
                connector_id = connection.id
            else:
                connector_id = existing.id
            discovery = await service.discover(
                organization_id=organization_id, connector_id=connector_id
            )
            await service.select_tags(
                organization_id=organization_id,
                connector_id=connector_id,
                payload=CanaryTagSelection(
                    source_tag_ids=discovery.tags, selected=True, monitoring_enabled=True
                ),
            )
            end = datetime.now(UTC).replace(tzinfo=None)
            result = await service.sync(
                organization_id=organization_id,
                connector_id=connector_id,
                start_time=(end - timedelta(hours=max(1, history_hours))).isoformat(),
                end_time=end.isoformat(),
            )
            await session.commit()
            print(f"simulated canary connector: {connector_id}")
            print(f"discovered tags: {len(discovery.tags)}")
            print(
                f"sync: status={result.status} received={result.records_received} "
                f"inserted={result.records_ingested} duplicate={result.records_duplicate} "
                f"missing={result.records_missing}"
            )
            print("all simulated readings are labelled SIMULATED")
            return 0
    except Exception:
        logger.exception("canary_seed_failed")
        return 1
    finally:
        await database.dispose()


async def _finish_run(
    database: Database,
    run_id: str,
    *,
    status: str,
    attempt: int,
    max_attempts: int,
    error: Exception | None = None,
) -> None:
    from datetime import UTC, datetime

    from app.models.platform import TaskRun

    async with database.session_factory()() as session:
        record = await session.get(TaskRun, run_id)
        if record is None:
            return
        record.status = status
        if status in {"succeeded", "failed"}:
            record.completed_at = datetime.now(UTC).replace(tzinfo=None)
        if error is not None:
            record.error_message = str(error)[:2000]
        record.metadata_json = {
            **(record.metadata_json or {}),
            "attempt": attempt,
            "max_attempts": max_attempts,
        }
        await session.commit()


async def _execute(
    name: str,
    settings: Settings,
    *,
    retries: int = 0,
    retry_delay: float = 5.0,
) -> int:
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
    from app.tasks.locking import acquire_task_lock, release_task_lock

    lock = None
    try:
        try:
            lock = await acquire_task_lock(database.engine, name)
        except Exception:
            logger.exception("task_lock_failed", extra={"event": "task_lock_failed", "task": name})
            return 1
        if lock is None:
            logger.info(
                "task_skipped_locked",
                extra={"event": "task_skipped_locked", "task": name},
            )
            return 0

        max_attempts = max(1, retries + 1)
        started = datetime.now(UTC).replace(tzinfo=None)
        async with database.session_factory()() as session:
            run = TaskRun(
                task_name=name,
                status="running",
                started_at=started,
                metadata_json={"attempt": 1, "max_attempts": max_attempts},
            )
            session.add(run)
            await session.commit()
            run_id = run.id

        for attempt in range(1, max_attempts + 1):
            try:
                await task.handler(context)
                await _finish_run(
                    database,
                    run_id,
                    status="succeeded",
                    attempt=attempt,
                    max_attempts=max_attempts,
                )
                return 0
            except Exception as exc:
                logger.exception(
                    "task_failed",
                    extra={
                        "event": "task_failed",
                        "task": name,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                    },
                )
                if attempt >= max_attempts:
                    await _finish_run(
                        database,
                        run_id,
                        status="failed",
                        attempt=attempt,
                        max_attempts=max_attempts,
                        error=exc,
                    )
                    return 1
                await _finish_run(
                    database,
                    run_id,
                    status="retrying",
                    attempt=attempt,
                    max_attempts=max_attempts,
                    error=exc,
                )
                await asyncio.sleep(min(retry_delay * (2 ** (attempt - 1)), 60.0))
        return 1
    finally:
        await release_task_lock(lock)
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
    if args.command == "seed-canary":
        return asyncio.run(_seed_canary(args.scenario, args.history_hours, settings))
    if args.command == "sync-permissions":
        return asyncio.run(_sync_permissions(settings))
    return asyncio.run(
        _execute(
            args.name,
            settings,
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
