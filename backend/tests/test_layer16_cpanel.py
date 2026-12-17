"""Layer 16 cPanel adapter and scheduled-task safety tests."""

from __future__ import annotations

import uuid
from wsgiref.util import setup_testing_defaults

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.cpanel import LifespanASGIMiddleware
from app.database.session import Database
from app.models.platform import TaskRun
from app.tasks.cli import _execute
from app.tasks.locking import acquire_task_lock, release_task_lock
from app.tasks.registry import register_task


def test_lifespan_wsgi_adapter_runs_startup_and_shutdown() -> None:
    events: list[str] = []

    async def asgi_app(scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            message = await receive()
            events.append(message["type"])
            await send({"type": "lifespan.startup.complete"})
            message = await receive()
            events.append(message["type"])
            await send({"type": "lifespan.shutdown.complete"})
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = LifespanASGIMiddleware(asgi_app)
    environ: dict[str, object] = {}
    setup_testing_defaults(environ)
    status: list[str] = []
    body = b"".join(middleware(environ, lambda value, headers, exc_info=None: status.append(value)))

    assert body == b"ok"
    assert status and status[0].startswith("200")
    assert events == ["lifespan.startup"]
    middleware.close()
    assert events == ["lifespan.startup", "lifespan.shutdown"]


@pytest.mark.asyncio
async def test_task_lock_is_exclusive_across_connections(database: Database) -> None:
    name = f"layer16-{uuid.uuid4().hex}"

    first = await acquire_task_lock(database.engine, name)
    assert first is not None

    second = await acquire_task_lock(database.engine, name)
    assert second is None

    await release_task_lock(first)

    third = await acquire_task_lock(database.engine, name)
    assert third is not None
    await release_task_lock(third)


@pytest.mark.asyncio
async def test_task_runner_retries_and_records_attempts(
    database: Database, settings: Settings
) -> None:
    attempts = 0
    name = f"layer16-retry-{uuid.uuid4().hex[:8]}"

    @register_task(name, "Layer 16 retry test task.")
    async def flaky(context) -> None:  # noqa: ANN001
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("transient failure")

    result = await _execute(name, settings, retries=1, retry_delay=0.01)

    assert result == 0
    assert attempts == 2

    async with database.session_factory()() as session:
        runs = list(
            (await session.execute(select(TaskRun).where(TaskRun.task_name == name))).scalars()
        )
    assert len(runs) == 1
    assert runs[0].status == "succeeded"
    assert runs[0].completed_at is not None
    assert runs[0].metadata_json == {"attempt": 2, "max_attempts": 2}
