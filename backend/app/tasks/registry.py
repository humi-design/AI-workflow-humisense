"""Task registry used by the cron CLI."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.core.config import Settings
from app.database.session import Database

TaskHandler = Callable[["TaskContext"], Awaitable[None]]


@dataclass(slots=True)
class TaskContext:
    settings: Settings
    database: Database
    logger: logging.Logger


@dataclass(frozen=True, slots=True)
class TaskDefinition:
    name: str
    description: str
    handler: TaskHandler


TASKS: dict[str, TaskDefinition] = {}


def register_task(name: str, description: str) -> Callable[[TaskHandler], TaskHandler]:
    def decorator(handler: TaskHandler) -> TaskHandler:
        if name in TASKS:
            raise ValueError(f"Task already registered: {name}")
        TASKS[name] = TaskDefinition(name=name, description=description, handler=handler)
        return handler

    return decorator


def get_task(name: str) -> TaskDefinition | None:
    return TASKS.get(name)


def list_tasks() -> list[TaskDefinition]:
    return [TASKS[name] for name in sorted(TASKS)]
