"""Cross-process task locks backed by MySQL.

cPanel cron starts a new process for every schedule. A process-local lock is
therefore not enough. MySQL ``GET_LOCK`` is held for the lifetime of one
dedicated connection, so a second cron invocation exits without duplicating
work while the first invocation is still running.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine


@dataclass(slots=True)
class TaskLock:
    connection: AsyncConnection | None
    name: str
    acquired: bool


def _lock_name(name: str) -> str:
    # MySQL limits lock names to 64 characters.
    return f"humisense-task:{name}"[:64]


async def acquire_task_lock(
    engine: AsyncEngine,
    name: str,
    *,
    timeout_seconds: int = 0,
) -> TaskLock | None:
    """Acquire an exclusive task lock, or return ``None`` when it is held.

    A non-MySQL engine returns a no-op lock. Production uses MySQL; tests that
    run against another dialect still exercise the task path.
    """
    lock_name = _lock_name(name)
    if engine.dialect.name != "mysql":
        return TaskLock(connection=None, name=lock_name, acquired=True)

    connection = await engine.connect()
    try:
        result = await connection.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": lock_name, "timeout": max(0, timeout_seconds)},
        )
        acquired = result.scalar()
    except Exception:
        await connection.close()
        raise

    if acquired != 1:
        await connection.close()
        return None
    return TaskLock(connection=connection, name=lock_name, acquired=True)


async def release_task_lock(lock: TaskLock | None) -> None:
    if lock is None or lock.connection is None:
        return
    try:
        await lock.connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": lock.name})
    finally:
        await lock.connection.close()
