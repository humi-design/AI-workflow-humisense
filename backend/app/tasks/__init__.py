"""Cron-compatible background tasks.

Run with ``python -m app.tasks.cli run <task>`` from a cPanel cron entry.
"""

from app.tasks.registry import TASKS, TaskContext, TaskDefinition, get_task, list_tasks

__all__ = ["TASKS", "TaskContext", "TaskDefinition", "get_task", "list_tasks"]
