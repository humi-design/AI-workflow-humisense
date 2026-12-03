"""Cron task registry and CLI tests."""

from __future__ import annotations

from app.core.config import Settings
from app.tasks import get_task, list_tasks
from app.tasks.cli import _execute, main


def test_db_check_is_registered() -> None:
    names = [task.name for task in list_tasks()]
    assert "db-check" in names
    assert get_task("db-check") is not None


async def test_db_check_executes(settings: Settings) -> None:
    assert await _execute("db-check", settings) == 0


async def test_unknown_task_fails(settings: Settings) -> None:
    assert await _execute("does-not-exist", settings) == 2


def test_cli_lists_tasks(monkeypatch, settings: Settings, capsys) -> None:
    monkeypatch.setattr("app.tasks.cli.get_settings", lambda: settings)
    assert main(["list"]) == 0
    assert "db-check" in capsys.readouterr().out


def test_cli_runs_task(monkeypatch, settings: Settings) -> None:
    monkeypatch.setattr("app.tasks.cli.get_settings", lambda: settings)
    assert main(["run", "db-check"]) == 0
