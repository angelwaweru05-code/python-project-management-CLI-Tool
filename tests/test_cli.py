"""End-to-end tests for the argparse CLI and Rich presentation layer."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest
from rich.console import Console

from project_tracker import __version__
from project_tracker.cli import build_parser, main
from project_tracker.ui import ConsoleUI

RunCli = Callable[..., tuple[int, str]]

ALL_COMMANDS = [
    "add-user",
    "list-users",
    "show-user",
    "update-user",
    "delete-user",
    "add-project",
    "list-projects",
    "search-projects",
    "show-project",
    "update-project",
    "delete-project",
    "add-task",
    "list-tasks",
    "show-task",
    "update-task",
    "complete-task",
    "reopen-task",
    "delete-task",
    "assign-user",
    "unassign-user",
    "dashboard",
]


@pytest.fixture
def workspace(run_cli: RunCli) -> RunCli:
    """CLI pre-populated with two users and two projects."""

    for args in (
        ("add-user", "--name", "Alex", "--email", "alex@example.com"),
        ("add-user", "--name", "Sam", "--email", "sam@example.com", "--role", "admin"),
        ("add-project", "--user", "Alex", "--title", "CLI Tool", "--description", "Build a CLI"),
        ("add-project", "--user", "Alex", "--title", "Website", "--description", "Marketing site"),
    ):
        code, output = run_cli(*args)
        assert code == 0, output
    return run_cli


# ----------------------------------------------------------------------
# Help, version, configuration, and entry point
# ----------------------------------------------------------------------
class TestEntryPoint:
    def test_parser_help_lists_every_command_and_examples(self) -> None:
        help_text = build_parser().format_help()
        for command in ALL_COMMANDS:
            assert command in help_text
        assert "--data-file" in help_text
        assert "Examples:" in help_text
        assert "Users can be referenced by ID, name, or email." in help_text

    @pytest.mark.parametrize(
        ("command", "expected_flag"),
        [
            ("add-user", "--name"),
            ("add-project", "--user"),
            ("search-projects", "--query"),
            ("add-task", "--assign"),
            ("update-task", "--clear-due-date"),
            ("assign-user", "--user"),
            ("dashboard", "per-user workload table"),
        ],
    )
    def test_subcommand_help(self, capsys: pytest.CaptureFixture[str], command: str, expected_flag: str) -> None:
        with pytest.raises(SystemExit) as excinfo:
            build_parser().parse_args([command, "--help"])
        assert excinfo.value.code == 0
        assert expected_flag in capsys.readouterr().out

    def test_version_flag(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as excinfo:
            build_parser().parse_args(["--version"])
        assert excinfo.value.code == 0
        assert f"project-tracker {__version__}" in capsys.readouterr().out

    def test_unknown_command_exits_with_argparse_error(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as excinfo:
            build_parser().parse_args(["not-a-command"])
        assert excinfo.value.code == 2
        assert "invalid choice" in capsys.readouterr().err

    def test_module_can_be_run_with_python_m(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-m", "project_tracker", "--version"],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert __version__ in result.stdout

    def test_default_console_and_environment_data_file(
        self, data_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("PROJECT_TRACKER_DATA", str(data_file))
        assert main(["add-user", "--name", "Alex"]) == 0
        captured = capsys.readouterr()
        assert "Added user Alex (U-0001)." in captured.out
        assert data_file.exists()
        assert main(["list-users"]) == 0
        assert "Alex" in capsys.readouterr().out

    def test_data_file_option_works_after_subcommand(self, tmp_path: Path) -> None:
        target = tmp_path / "after.json"
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, color_system=None, width=160)
        exit_code = main(
            ["add-user", "--name", "Alex", "--data-file", str(target)],
            ui=ConsoleUI(console),
        )
        assert exit_code == 0
        assert "Added user Alex" in output.getvalue()
        saved = json.loads(target.read_text(encoding="utf-8"))
        assert saved["users"][0]["name"] == "Alex"

    def test_dynamic_values_are_not_interpreted_as_rich_markup(self, run_cli: RunCli) -> None:
        literal_name = "[bold]Alex[/bold]"
        code, output = run_cli("add-user", "--name", literal_name)
        assert code == 0
        assert literal_name in output
        code, output = run_cli("list-users")
        assert code == 0
        assert literal_name in output


# ----------------------------------------------------------------------
# Users through the CLI
# ----------------------------------------------------------------------
class TestUserCommands:
    def test_empty_list_users_shows_guidance(self, run_cli: RunCli) -> None:
        code, output = run_cli("list-users")
        assert code == 0
        assert "No users yet." in output
        assert "project-tracker add-user" in output

    def test_add_list_show_update_delete_user_flow(self, run_cli: RunCli) -> None:
        code, output = run_cli("add-user", "--name", "Alex", "--email", "Alex@Example.com")
        assert code == 0
        assert "Added user Alex (U-0001)." in output

        code, output = run_cli("add-user", "--name", "Sam", "--role", "admin")
        assert code == 0
        assert "Added admin user Sam (U-0002)." in output

        code, output = run_cli("list-users")
        assert code == 0
        assert "Users (2)" in output
        assert "U-0001" in output
        assert "alex@example.com" in output
        assert "Member" in output
        assert "Admin" in output
        assert "—" in output  # Sam has no email

        code, output = run_cli("show-user", "alex@example.com")
        assert code == 0
        assert "User · Alex" in output
        assert "Alex (U-0001)" not in output  # panel title shows the name only
        assert "Email: alex@example.com" in output
        assert "No projects yet." in output
        assert "project-tracker add-project" in output

        code, output = run_cli("update-user", "Alex", "--name", "Alexander", "--email", "")
        assert code == 0
        assert "Updated user Alexander (U-0001)." in output

        code, output = run_cli("show-user", "U-0001")
        assert code == 0
        assert "User · Alexander" in output
        assert "Email: —" in output

        code, output = run_cli("delete-user", "U-0001")
        assert code == 0
        assert "Deleted user Alexander (U-0001)." in output

        code, output = run_cli("list-users")
        assert code == 0
        assert "Alexander" not in output
        assert "Sam" in output

    def test_user_errors_are_friendly_and_exit_nonzero(self, workspace: RunCli) -> None:
        code, output = workspace("add-user", "--name", "alex")
        assert code == 1
        assert "Error:" in output
        assert "already exists" in output

        code, output = workspace("add-user", "--name", "Maya", "--email", "bad-email")
        assert code == 1
        assert "not a valid email" in output

        code, output = workspace("show-user", "Nobody")
        assert code == 1
        assert "was not found" in output

        code, output = workspace("update-user", "Alex")
        assert code == 1
        assert "Provide at least one field to update" in output

        code, output = workspace("update-user", "Alex", "--name", "sam")
        assert code == 1
        assert "already exists" in output

    def test_user_update_can_clear_email_and_keep_name(self, workspace: RunCli) -> None:
        code, output = workspace("update-user", "Alex", "--email", "")
        assert code == 0
        assert "Updated user Alex (U-0001)." in output

    def test_delete_user_with_projects_requires_cascade(self, workspace: RunCli) -> None:
        code, output = workspace("delete-user", "Alex")
        assert code == 1
        assert "--cascade" in output

        code, output = workspace("delete-user", "Alex", "--cascade")
        assert code == 0
        assert "Deleted user Alex (U-0001) and 2 owned project(s)." in output

        code, output = workspace("list-users")
        assert "Alex" not in output
        code, output = workspace("list-projects")
        assert code == 0
        assert "No projects yet." in output

    def test_delete_user_without_owned_projects(self, workspace: RunCli) -> None:
        code, output = workspace("delete-user", "Sam")
        assert code == 0
        assert "Deleted user Sam (U-0002)." in output


# ----------------------------------------------------------------------
# Projects through the CLI
# ----------------------------------------------------------------------
class TestProjectCommands:
    def test_empty_list_projects_shows_guidance(self, run_cli: RunCli) -> None:
        code, output = run_cli("list-projects")
        assert code == 0
        assert "No projects yet." in output
        assert "project-tracker add-project" in output

    def test_add_list_show_update_delete_project_flow(self, run_cli: RunCli) -> None:
        run_cli("add-user", "--name", "Alex", "--email", "alex@example.com")
        run_cli("add-user", "--name", "Sam")

        code, output = run_cli(
            "add-project",
            "--user",
            "Alex",
            "--title",
            "CLI Tool",
            "--description",
            "Build a friendly CLI",
            "--due-date",
            "2099-01-31",
        )
        assert code == 0
        assert "Added project 'CLI Tool' (P-0001) for Alex." in output

        code, output = run_cli(
            "add-project", "-u", "alex@example.com", "-t", "Website", "-d", "Public marketing site"
        )
        assert code == 0
        assert "Added project 'Website' (P-0002) for Alex." in output

        code, output = run_cli("list-projects")
        assert code == 0
        assert "Projects" in output
        assert "CLI Tool" in output
        assert "Website" in output
        assert "P-0001" in output
        assert "31 Jan 2099" in output
        assert "No tasks" in output

        code, output = run_cli("list-projects", "--user", "Alex")
        assert code == 0
        assert "Projects for Alex" in output
        assert "Website" in output

        code, output = run_cli("list-projects", "--user", "Sam")
        assert code == 0
        assert "No projects match those filters." in output

        code, output = run_cli("list-projects", "--status", "active", "--search", "marketing")
        assert code == 0
        assert "Website" in output
        assert "CLI Tool" not in output

        code, output = run_cli("search-projects", "--query", "marketing", "--user", "Alex")
        assert code == 0
        assert 'Search results for "marketing"' in output
        assert "Website" in output
        assert "CLI Tool" not in output

        code, output = run_cli("search-projects", "-q", "marketing", "--user", "Sam")
        assert code == 0
        assert 'No projects matched "marketing" for Sam.' in output
        assert "Try a shorter or different search term." in output

        code, output = run_cli("show-project", "CLI Tool")
        assert code == 0
        assert "Project · CLI Tool" in output
        assert "Owner: Alex (U-0001)" in output
        assert "Status: Active" in output
        assert "Progress: 0/0 tasks complete (0%)" in output
        assert "Due: 31 Jan 2099" in output
        assert "Description: Build a friendly CLI" in output
        assert "No tasks yet." in output
        assert "project-tracker add-task --project \"P-0001\"" in output

        code, output = run_cli(
            "update-project",
            "CLI Tool",
            "--title",
            "CLI Toolkit",
            "--description",
            "Updated description",
            "--status",
            "completed",
            "--due-date",
            "2099-02-28",
        )
        assert code == 0
        assert "Updated project 'CLI Toolkit' (P-0001)." in output

        code, output = run_cli("show-project", "P-0001")
        assert code == 0
        assert "Project · CLI Toolkit" in output
        assert "Status: Completed" in output
        assert "Description: Updated description" in output
        assert "Due: 28 Feb 2099" in output

        code, output = run_cli("update-project", "P-0001", "--clear-due-date")
        assert code == 0
        code, output = run_cli("show-project", "P-0001")
        assert "Due: —" in output

        code, output = run_cli("delete-project", "CLI Toolkit")
        assert code == 0
        assert "Deleted project 'CLI Toolkit' (P-0001)." in output

        code, output = run_cli("list-projects")
        assert "Website" in output
        assert "CLI Toolkit" not in output

    def test_project_update_requires_something_to_change(self, workspace: RunCli) -> None:
        code, output = workspace("update-project", "CLI Tool")
        assert code == 1
        assert "Provide at least one field to update" in output

    def test_ambiguous_project_titles_need_user(self, workspace: RunCli) -> None:
        run_cli = workspace
        code, output = run_cli("add-project", "--user", "Alex", "--title", "Shared Roadmap")
        assert code == 0, output
        code, output = run_cli("add-project", "--user", "Sam", "--title", "Shared Roadmap")
        assert code == 0, output

        code, output = run_cli("show-project", "Shared Roadmap")
        assert code == 1
        assert "ambiguous" in output
        assert "add --user" in " ".join(output.lower().split())

        code, output = run_cli("show-project", "Shared Roadmap", "--user", "Sam")
        assert code == 0
        assert "Owner: Sam (U-0002)" in output

        code, output = run_cli("update-project", "Shared Roadmap", "--user", "Sam", "--status", "archived")
        assert code == 0
        assert "Updated project 'Shared Roadmap'" in output

        code, output = run_cli("delete-project", "Shared Roadmap", "--user", "Sam")
        assert code == 0
        code, output = run_cli("show-project", "Shared Roadmap")
        assert code == 0
        assert "Owner: Alex (U-0001)" in output

    def test_delete_project_with_tasks_requires_force(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "Website", "--title", "Landing page")
        code, output = run_cli("delete-project", "Website")
        assert code == 1
        assert "--force" in output

        code, output = run_cli("delete-project", "Website", "--force")
        assert code == 0
        assert "Deleted project 'Website' (P-0002) and its 1 task(s)." in output

        code, output = run_cli("list-tasks")
        assert code == 0
        assert "No tasks yet." in output

    def test_project_validation_errors(self, workspace: RunCli) -> None:
        code, output = workspace("add-project", "--user", "Alex", "--title", "Bad Date", "--due-date", "soon")
        assert code == 1
        assert "Invalid due date" in output

        code, output = workspace(
            "add-project", "--user", "Alex", "--title", "cli tool"
        )
        assert code == 1
        assert "already has a project" in output

        code, output = workspace("add-project", "--user", "Nobody", "--title", "X")
        assert code == 1
        assert "was not found" in output

        code, output = workspace("list-projects", "--status", "completed")
        assert code == 0
        assert "No projects match those filters." in output


# ----------------------------------------------------------------------
# Tasks through the CLI
# ----------------------------------------------------------------------
class TestTaskCommands:
    def test_empty_list_tasks_shows_guidance(self, run_cli: RunCli) -> None:
        code, output = run_cli("list-tasks")
        assert code == 0
        assert "No tasks yet." in output
        assert "project-tracker add-task" in output

    def test_add_list_show_update_task_flow(self, workspace: RunCli) -> None:
        run_cli = workspace
        code, output = run_cli(
            "add-task",
            "--project",
            "CLI Tool",
            "--title",
            "Implement add-task",
            "--description",
            "Wire the command into argparse",
            "--priority",
            "high",
            "--due-date",
            "2099-01-15",
            "--assign",
            "Alex",
            "--assign",
            "sam@example.com",
        )
        assert code == 0
        assert "Added task 'Implement add-task' (T-0001) to project 'CLI Tool'." in output
        assert "Assigned to Alex, Sam." in output

        code, output = run_cli("add-task", "--project", "Website", "--title", "Design landing page")
        assert code == 0
        assert "Added task 'Design landing page' (T-0002) to project 'Website'." in output
        assert "Assigned to" not in output

        code, output = run_cli("list-tasks")
        assert code == 0
        assert "T-0001" in output
        assert "T-0002" in output
        assert "High" in output
        assert "Alex, Sam" in output
        assert "Unassigned" in output
        assert "15 Jan 2099" in output

        code, output = run_cli("list-tasks", "--project", "CLI Tool")
        assert code == 0
        assert "Tasks in CLI Tool" in output
        assert "Implement add-task" in output
        assert "Design landing page" not in output

        code, output = run_cli("list-tasks", "--assignee", "Sam")
        assert code == 0
        assert "Tasks assigned to Sam" in output
        assert "Implement add-task" in output
        assert "Design landing page" not in output

        code, output = run_cli("list-tasks", "--status", "open")
        assert code == 0
        assert "Implement add-task" in output
        assert "Design landing page" in output

        code, output = run_cli("list-tasks", "--priority", "medium")
        assert code == 0
        assert "Design landing page" in output
        assert "Implement add-task" not in output

        code, output = run_cli("list-tasks", "--search", "landing")
        assert code == 0
        assert 'Tasks matching "landing"' in output
        assert "Design landing page" in output
        assert "Implement add-task" not in output

        code, output = run_cli("list-tasks", "--status", "done")
        assert code == 0
        assert "No tasks match those filters." in output

        code, output = run_cli("show-task", "Implement add-task")
        assert code == 0
        assert "Task · Implement add-task" in output
        assert "Project: CLI Tool (P-0001)" in output
        assert "Status: To do" in output
        assert "Priority: High" in output
        assert "Assignees: Alex, Sam" in output
        assert "Wire the command into argparse" in output
        assert "Due: 15 Jan 2099" in output

        code, output = run_cli(
            "update-task",
            "Implement add-task",
            "--title",
            "Ship add-task",
            "--description",
            "Updated description",
            "--priority",
            "critical",
            "--status",
            "in_progress",
            "--due-date",
            "2099-02-01",
        )
        assert code == 0
        assert "Updated task 'Ship add-task' (T-0001)." in output

        code, output = run_cli("show-task", "T-0001")
        assert code == 0
        assert "Task · Ship add-task" in output
        assert "Status: In progress" in output
        assert "Priority: Critical" in output
        assert "Due: 1 Feb 2099" in output
        assert "Updated description" in output

        code, output = run_cli("update-task", "T-0001", "--clear-due-date")
        assert code == 0
        code, output = run_cli("show-task", "T-0001")
        assert "Due: —" in output

    def test_update_task_requires_something_to_change(self, workspace: RunCli) -> None:
        workspace("add-task", "--project", "CLI Tool", "--title", "Task")
        code, output = workspace("update-task", "Task")
        assert code == 1
        assert "Provide at least one field to update" in output

    def test_complete_and_reopen_task(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "CLI Tool", "--title", "Only task", "--due-date", "2099-01-01")

        code, output = run_cli("complete-task", "Only task")
        assert code == 0
        assert "Completed task 'Only task' (T-0001)." in output
        assert "All tasks in 'CLI Tool' are done." in output
        assert "update-project P-0001 --status completed" in output

        code, output = run_cli("show-task", "Only task")
        assert code == 0
        assert "Status: Done" in output
        assert "Completed:" in output

        code, output = run_cli("complete-task", "Only task")
        assert code == 0
        assert "is already complete." in output

        code, output = run_cli("reopen-task", "Only task")
        assert code == 0
        assert "Reopened task 'Only task' (T-0001)." in output

        code, output = run_cli("show-task", "Only task")
        assert "Status: To do" in output
        assert "Completed:" not in output

        code, output = run_cli("reopen-task", "Only task")
        assert code == 0
        assert "is not completed; nothing to reopen." in output

    def test_complete_reopen_errors(self, workspace: RunCli) -> None:
        code, output = workspace("complete-task", "Missing")
        assert code == 1
        assert "was not found" in output

        code, output = workspace("reopen-task", "Missing")
        assert code == 1
        assert "was not found" in output

    def test_assign_and_unassign_user(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "CLI Tool", "--title", "Review PR")

        code, output = run_cli("assign-user", "Review PR", "--user", "Sam")
        assert code == 0
        assert "Assigned Sam to task 'Review PR' (T-0001)." in output

        code, output = run_cli("show-task", "Review PR")
        assert "Assignees: Sam" in output

        code, output = run_cli("assign-user", "Review PR", "--user", "Sam")
        assert code == 1
        assert "already assigned" in output

        code, output = run_cli("assign-user", "Review PR", "--user", "Alex")
        assert code == 0

        code, output = run_cli("unassign-user", "T-0001", "--user", "Sam")
        assert code == 0
        assert "Unassigned Sam from task 'Review PR' (T-0001)." in output

        code, output = run_cli("show-task", "Review PR")
        assert "Assignees: Alex" in output

        code, output = run_cli("unassign-user", "Review PR", "--user", "Sam")
        assert code == 1
        assert "not assigned" in output

        code, output = run_cli("unassign-user", "Review PR", "--user", "Nobody")
        assert code == 1
        assert "was not found" in output

    def test_delete_task(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "Website", "--title", "Landing page")

        code, output = run_cli("delete-task", "Landing page")
        assert code == 0
        assert "Deleted task 'Landing page' (T-0001) from project 'Website'." in output

        code, output = run_cli("list-tasks")
        assert "No tasks yet." in output

        code, output = run_cli("delete-task", "Landing page")
        assert code == 1
        assert "was not found" in output

    def test_ambiguous_task_titles_need_project(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "CLI Tool", "--title", "Shared task")
        run_cli("add-task", "--project", "Website", "--title", "Shared task")

        code, output = run_cli("show-task", "Shared task")
        assert code == 1
        assert "ambiguous" in output
        assert "add --project" in " ".join(output.lower().split())

        code, output = run_cli("show-task", "Shared task", "--project", "Website")
        assert code == 0
        assert "Project: Website (P-0002)" in output

        code, output = run_cli("complete-task", "Shared task", "--project", "Website")
        assert code == 0
        assert "Completed task 'Shared task'" in output

        code, output = run_cli("list-tasks", "--status", "done")
        assert code == 0
        assert "Website" in output
        assert "CLI Tool" not in output

        code, output = run_cli("show-task", "Shared task", "--project", "CLI Tool")
        assert code == 0
        assert "Project: CLI Tool (P-0001)" in output

    def test_task_scoping_and_validation_errors(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "CLI Tool", "--title", "Task one")

        code, output = run_cli("show-task", "Task one", "--project", "Website")
        assert code == 1
        assert "was not found" in output
        assert "Website" in output

        code, output = run_cli("add-task", "--project", "CLI Tool", "--title", "task ONE")
        assert code == 1
        assert "already has a task" in output

        code, output = run_cli("add-task", "--project", "Missing", "--title", "Task")
        assert code == 1
        assert "was not found" in output

        code, output = run_cli("add-task", "--project", "CLI Tool", "--title", "Bad date task", "--due-date", "whenever")
        assert code == 1
        assert "Invalid due date" in output

        code, output = run_cli("add-task", "--project", "CLI Tool", "--title", "Bad assign", "--assign", "Nobody")
        assert code == 1
        assert "was not found" in output


# ----------------------------------------------------------------------
# Dashboard and persistence through the CLI
# ----------------------------------------------------------------------
class TestDashboardAndPersistence:
    def test_dashboard_on_empty_tracker(self, run_cli: RunCli) -> None:
        code, output = run_cli("dashboard")
        assert code == 0
        assert "Dashboard" in output
        assert "Users" in output
        assert "0 total (0 admins)" in output
        assert "0% of tasks done (0/0)" in output
        assert "No users yet. Add your first team member to see workload here." in output
        assert "Team workload" not in output

    def test_dashboard_with_data(self, workspace: RunCli) -> None:
        run_cli = workspace
        run_cli("add-task", "--project", "CLI Tool", "--title", "Task A", "--assign", "Alex")
        run_cli("add-task", "--project", "CLI Tool", "--title", "Task B", "--assign", "Sam")
        run_cli("complete-task", "Task A")

        code, output = run_cli("dashboard")
        assert code == 0
        assert "Dashboard" in output
        assert "2 total (1 admin)" in output
        assert "2 total · 2 active · 0 completed · 0 archived" in output
        assert "2 total · 1 done · 1 open (1 to do, 0 in progress)" in output
        assert "0 overdue · 0 unassigned" in output
        assert "50% of tasks done (1/2)" in output
        assert "Team workload" in output
        assert "Alex (U-0001)" in output
        assert "Sam (U-0002)" in output
        assert "Admin" in output

    def test_data_is_persisted_across_cli_invocations(self, run_cli: RunCli, data_file: Path) -> None:
        steps = [
            ("add-user", "--name", "Alex", "--email", "alex@example.com"),
            ("add-project", "--user", "Alex", "--title", "CLI Tool"),
            ("add-task", "--project", "CLI Tool", "--title", "Persist me", "--assign", "Alex"),
            ("complete-task", "Persist me"),
        ]
        for args in steps:
            code, output = run_cli(*args)
            assert code == 0, output

        saved = json.loads(data_file.read_text(encoding="utf-8"))
        assert saved["schema_version"] == 1
        assert saved["users"][0]["id"] == "U-0001"
        assert saved["projects"][0]["owner_id"] == "U-0001"
        task = saved["tasks"][0]
        assert task["project_id"] == "P-0001"
        assert task["assignee_ids"] == ["U-0001"]
        assert task["status"] == "done"
        assert task["completed_at"] is not None

        code, output = run_cli("list-tasks", "--status", "done")
        assert code == 0
        assert "Persist me" in output
        assert "Done" in output

        code, output = run_cli("show-user", "Alex")
        assert code == 0
        assert "Projects owned: 1" in output
        assert "CLI Tool" in output
        assert "1/1 (100%)" in output

    def test_no_save_on_failed_or_read_only_commands(self, run_cli: RunCli, data_file: Path) -> None:
        code, output = run_cli("list-users")
        assert code == 0
        assert not data_file.exists()

        code, output = run_cli("add-user", "--name", "Alex")
        assert code == 0
        before = data_file.read_text(encoding="utf-8")
        code, output = run_cli("add-user", "--name", "Alex")
        assert code == 1
        assert data_file.read_text(encoding="utf-8") == before

    def test_corrupted_data_file_is_reported_cleanly(self, run_cli: RunCli, data_file: Path) -> None:
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_text('{"schema_version": 1, "users": [}', encoding="utf-8")

        code, output = run_cli("list-users")
        assert code == 1
        assert "Error:" in output
        assert "not valid JSON" in output

        data_file.write_text(json.dumps({"schema_version": 99, "users": [], "projects": [], "tasks": []}), encoding="utf-8")
        code, output = run_cli("dashboard")
        assert code == 1
        assert "Unsupported data schema version 99" in output
