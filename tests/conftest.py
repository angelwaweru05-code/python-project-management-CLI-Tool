"""Shared pytest fixtures for unit, persistence, and CLI tests."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Callable

import pytest
from rich.console import Console

from project_tracker.cli import main
from project_tracker.repository import ProjectTracker
from project_tracker.storage import JsonStorage
from project_tracker.ui import ConsoleUI


@pytest.fixture
def data_file(tmp_path: Path) -> Path:
    """An isolated JSON data file inside a fresh temporary directory."""

    return tmp_path / "data" / "tracker.json"


@pytest.fixture
def tracker(data_file: Path) -> ProjectTracker:
    """An empty tracker whose storage points at the temporary data file."""

    return ProjectTracker.load(JsonStorage(data_file))


@pytest.fixture
def run_cli(data_file: Path) -> Callable[..., tuple[int, str]]:
    """Invoke the CLI in-process and capture its rendered output.

    Usage: ``code, output = run_cli("add-user", "--name", "Alex")``.
    Pass ``data_file_path=...`` to target a different file.
    """

    def _run(*args: Any, data_file_path: Path | None = None) -> tuple[int, str]:
        output = io.StringIO()
        console = Console(
            file=output,
            force_terminal=False,
            color_system=None,
            width=160,
        )
        argv = [
            "--data-file",
            str(data_file_path or data_file),
            *(str(arg) for arg in args),
        ]
        exit_code = main(argv, ui=ConsoleUI(console))
        return exit_code, output.getvalue()

    return _run


@pytest.fixture
def sample_tracker(tracker: ProjectTracker) -> ProjectTracker:
    """A small, realistic data set used by repository and CLI tests."""

    tracker.add_user("Alex", "alex@example.com")
    tracker.add_user("Sam", "sam@example.com", role="admin")

    tracker.add_project(
        "Alex",
        "CLI Tool",
        description="Command-line project management tool",
        due_date="2099-01-31",
    )
    tracker.add_project(
        "Alex",
        "Website",
        description="Public marketing site",
        due_date="2099-06-30",
    )

    tracker.add_task(
        "CLI Tool",
        "Implement add-task",
        description="Wire the add-task command into argparse",
        priority="high",
        assignees=["Alex", "Sam"],
    )
    tracker.add_task("CLI Tool", "Write README", priority="low")
    done = tracker.add_task("CLI Tool", "Publish release", priority="medium", assignees=["Alex"])
    tracker.complete_task(done.id)
    tracker.add_task("Website", "Design landing page", priority="medium", assignees=["Sam"])
    in_progress = tracker.get_task("Design landing page")
    tracker.update_task(in_progress.id, status="in_progress")
    tracker.save()
    return tracker
