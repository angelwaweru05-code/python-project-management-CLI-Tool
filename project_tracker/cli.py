"""Command-line interface for Project Tracker CLI.

The module is intentionally thin: ``build_parser`` defines the command
surface, ``_handle_*`` functions translate arguments into ``ProjectTracker``
calls, and ``main`` wires everything together with consistent error handling.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Callable, Sequence

from rich.text import Text

from project_tracker import __version__
from project_tracker.exceptions import TrackerError, ValidationError
from project_tracker.models import PROJECT_STATUSES, TASK_PRIORITIES, TASK_STATUSES, USER_ROLES
from project_tracker.repository import ProjectTracker
from project_tracker.storage import JsonStorage
from project_tracker.ui import STATUS_LABELS, ConsoleUI

DEFAULT_DATA_FILE = Path("data") / "tracker.json"
DATA_FILE_ENV = "PROJECT_TRACKER_DATA"
TASK_STATUS_FILTERS = ("open", "todo", "in_progress", "done")

EPILOG = """\
Examples:
  project-tracker add-user --name "Alex" --email alex@example.com
  project-tracker add-user --name "Sam" --role admin
  project-tracker add-project --user "Alex" --title "CLI Tool" --due-date 2027-03-31
  project-tracker add-task --project "CLI Tool" --title "Implement add-task" --assign "Alex"
  project-tracker list-projects --user "Alex" --search "cli"
  project-tracker assign-user "Implement add-task" --user "Sam" --project "CLI Tool"
  project-tracker complete-task "Implement add-task"
  project-tracker dashboard

Tips:
  • Users can be referenced by ID, name, or email.
  • Projects and tasks accept IDs or titles. Use --user or --project to resolve duplicates.
  • Data is stored in data/tracker.json unless --data-file or $PROJECT_TRACKER_DATA is set.
"""


def _command(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    description: str,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        name,
        help=help_text,
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Hidden on subcommands so ``--data-file`` works both before and after the
    # command name without showing duplicate help entries.
    parser.add_argument(
        "--data-file",
        metavar="PATH",
        type=Path,
        default=argparse.SUPPRESS,
        help=argparse.SUPPRESS,
    )
    return parser


def _add_due_date_update_options(parser: argparse.ArgumentParser, noun: str) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--due-date",
        metavar="DATE",
        help=f"Set the {noun} due date (YYYY-MM-DD recommended, e.g. 2027-01-31)",
    )
    group.add_argument(
        "--clear-due-date",
        action="store_true",
        help=f"Remove the {noun} due date",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create and return the fully configured argument parser."""

    parser = argparse.ArgumentParser(
        prog="project-tracker",
        description=(
            "Manage users, projects, and tasks from the command line. "
            "Changes are saved to a local JSON file."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--data-file",
        metavar="PATH",
        type=Path,
        default=None,
        help=(
            "Path to the JSON data file "
            f"(default: {DEFAULT_DATA_FILE.as_posix()} or $PROJECT_TRACKER_DATA)"
        ),
    )
    subparsers = parser.add_subparsers(
        dest="command",
        metavar="<command>",
        title="commands",
        required=True,
    )

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    p = _command(subparsers, "add-user", "Create a new user", "Create a new team member or administrator.")
    p.add_argument("--name", required=True, metavar="NAME", help="Display name (must be unique)")
    p.add_argument("--email", metavar="EMAIL", help="Optional email address (must be unique)")
    p.add_argument(
        "--role",
        choices=USER_ROLES,
        default="member",
        help="Role: member or admin (default: member)",
    )
    p.set_defaults(handler=_handle_add_user)

    p = _command(subparsers, "list-users", "List all users", "List every user with project counts.")
    p.set_defaults(handler=_handle_list_users)

    p = _command(
        subparsers,
        "show-user",
        "Show a user and their projects",
        "Show a user's profile and every project they own.",
    )
    p.add_argument("user", metavar="USER", help="User ID, name, or email")
    p.set_defaults(handler=_handle_show_user)

    p = _command(
        subparsers,
        "update-user",
        "Edit a user's name or email",
        "Update a user's name and/or email. Roles are set when a user is created.",
    )
    p.add_argument("user", metavar="USER", help="User ID, name, or email")
    p.add_argument("--name", metavar="NAME", help="New display name")
    p.add_argument("--email", metavar="EMAIL", help="New email; pass an empty string to clear it")
    p.set_defaults(handler=_handle_update_user)

    p = _command(
        subparsers,
        "delete-user",
        "Delete a user",
        "Delete a user. Users who own projects need --cascade, which also deletes their projects and tasks.",
    )
    p.add_argument("user", metavar="USER", help="User ID, name, or email")
    p.add_argument(
        "--cascade",
        action="store_true",
        help="Also delete every project (and its tasks) owned by this user",
    )
    p.set_defaults(handler=_handle_delete_user)

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    p = _command(
        subparsers,
        "add-project",
        "Add a project for a user",
        "Create a project owned by a specific user.",
    )
    p.add_argument("--user", "-u", required=True, metavar="USER", help="Owner (ID, name, or email)")
    p.add_argument("--title", "-t", required=True, metavar="TITLE", help="Project title (unique per owner)")
    p.add_argument("--description", "-d", metavar="TEXT", default="", help="Optional description")
    p.add_argument("--due-date", metavar="DATE", help="Optional due date (e.g. 2027-01-31)")
    p.set_defaults(handler=_handle_add_project)

    p = _command(
        subparsers,
        "list-projects",
        "List or filter projects",
        "List projects. Filter by owner, status, or search text across titles, descriptions, owners, and tasks.",
    )
    p.add_argument("--user", "-u", metavar="USER", help="Only show projects owned by this user")
    p.add_argument("--status", choices=PROJECT_STATUSES, help="Only show projects with this status")
    p.add_argument("--search", "-s", metavar="TEXT", help="Only show projects matching all search words")
    p.set_defaults(handler=_handle_list_projects)

    p = _command(
        subparsers,
        "search-projects",
        "Search projects",
        "Search projects by text and optionally restrict results to a specific user.",
    )
    p.add_argument("--query", "-q", required=True, metavar="TEXT", help="Text to search for")
    p.add_argument("--user", "-u", metavar="USER", help="Only search projects owned by this user")
    p.add_argument("--status", choices=PROJECT_STATUSES, help="Only include projects with this status")
    p.set_defaults(handler=_handle_search_projects)

    p = _command(
        subparsers,
        "show-project",
        "Show a project and its tasks",
        "Show project details, progress, contributors, and tasks. Use --user when two owners share a title.",
    )
    p.add_argument("project", metavar="PROJECT", help="Project ID or title")
    p.add_argument("--user", "-u", metavar="USER", help="Owner used to disambiguate the project title")
    p.set_defaults(handler=_handle_show_project)

    p = _command(
        subparsers,
        "update-project",
        "Edit a project",
        "Update a project's title, description, status, or due date.",
    )
    p.add_argument("project", metavar="PROJECT", help="Project ID or title")
    p.add_argument("--user", "-u", metavar="USER", help="Owner used to disambiguate the project title")
    p.add_argument("--title", "-t", metavar="TITLE", help="New title")
    p.add_argument("--description", "-d", metavar="TEXT", help="New description")
    p.add_argument("--status", choices=PROJECT_STATUSES, help="New status")
    _add_due_date_update_options(p, "project")
    p.set_defaults(handler=_handle_update_project)

    p = _command(
        subparsers,
        "delete-project",
        "Delete a project",
        "Delete a project. Projects with tasks need --force, which also deletes those tasks.",
    )
    p.add_argument("project", metavar="PROJECT", help="Project ID or title")
    p.add_argument("--user", "-u", metavar="USER", help="Owner used to disambiguate the project title")
    p.add_argument("--force", action="store_true", help="Also delete all tasks in the project")
    p.set_defaults(handler=_handle_delete_project)

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    p = _command(
        subparsers,
        "add-task",
        "Add a task to a project",
        "Create a task inside a project and optionally assign contributors immediately.",
    )
    p.add_argument("--project", "-p", required=True, metavar="PROJECT", help="Project ID or title")
    p.add_argument("--title", "-t", required=True, metavar="TITLE", help="Task title (unique within the project)")
    p.add_argument("--description", "-d", metavar="TEXT", default="", help="Optional description")
    p.add_argument(
        "--priority",
        choices=TASK_PRIORITIES,
        default="medium",
        help="Priority: low, medium, high, or critical (default: medium)",
    )
    p.add_argument("--due-date", metavar="DATE", help="Optional due date (e.g. 2027-01-31)")
    p.add_argument(
        "--assign",
        "-a",
        action="append",
        metavar="USER",
        help="Assign a contributor (repeat --assign for more than one)",
    )
    p.set_defaults(handler=_handle_add_task)

    p = _command(
        subparsers,
        "list-tasks",
        "List or filter tasks",
        "List tasks with optional filters for project, assignee, status, priority, and search text.",
    )
    p.add_argument("--project", "-p", metavar="PROJECT", help="Only show tasks in this project")
    p.add_argument("--assignee", "-a", metavar="USER", help="Only show tasks assigned to this user")
    p.add_argument(
        "--status",
        choices=TASK_STATUS_FILTERS,
        help="Filter by status; 'open' means todo or in progress",
    )
    p.add_argument("--priority", choices=TASK_PRIORITIES, help="Filter by priority")
    p.add_argument("--search", "-s", metavar="TEXT", help="Only show tasks matching all search words")
    p.set_defaults(handler=_handle_list_tasks)

    p = _command(
        subparsers,
        "show-task",
        "Show task details",
        "Show all details for a task. Use --project when a title exists in more than one project.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_show_task)

    p = _command(
        subparsers,
        "update-task",
        "Edit a task",
        "Update a task's title, description, priority, status, or due date.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.add_argument("--title", "-t", metavar="TITLE", help="New title")
    p.add_argument("--description", "-d", metavar="TEXT", help="New description")
    p.add_argument("--priority", choices=TASK_PRIORITIES, help="New priority")
    p.add_argument("--status", choices=TASK_STATUSES, help="New status")
    _add_due_date_update_options(p, "task")
    p.set_defaults(handler=_handle_update_task)

    p = _command(
        subparsers,
        "complete-task",
        "Mark a task as complete",
        "Mark a task as done and record its completion time.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_complete_task)

    p = _command(
        subparsers,
        "reopen-task",
        "Reopen a completed task",
        "Move a completed task back to 'todo' and clear its completion time.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_reopen_task)

    p = _command(
        subparsers,
        "delete-task",
        "Delete a task",
        "Remove a task from its project.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_delete_task)

    p = _command(
        subparsers,
        "assign-user",
        "Assign a user to a task",
        "Add a contributor to a task (many-to-many relationship).",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--user", "-u", required=True, metavar="USER", help="User to assign")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_assign_user)

    p = _command(
        subparsers,
        "unassign-user",
        "Remove a user from a task",
        "Remove a contributor from a task.",
    )
    p.add_argument("task", metavar="TASK", help="Task ID or title")
    p.add_argument("--user", "-u", required=True, metavar="USER", help="User to unassign")
    p.add_argument("--project", "-p", metavar="PROJECT", help="Project used to disambiguate the task title")
    p.set_defaults(handler=_handle_unassign_user)

    # ------------------------------------------------------------------
    # Overview
    # ------------------------------------------------------------------
    p = _command(
        subparsers,
        "dashboard",
        "Show an overview and team workload",
        "Show totals for users, projects, and tasks, plus a per-user workload table.",
    )
    p.set_defaults(handler=_handle_dashboard)

    return parser


# ----------------------------------------------------------------------
# User command handlers
# ----------------------------------------------------------------------
def _handle_add_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    user = tracker.add_user(args.name, email=args.email, role=args.role)
    tracker.save()
    role_label = "admin user" if user.can_manage_users else "user"
    ui.success(f"Added {role_label} {user.name} ({user.id}).")


def _handle_list_users(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    users = tracker.list_users()
    if not users:
        ui.info("No users yet.")
        ui.hint('Add one with: project-tracker add-user --name "Alex" --email alex@example.com')
        return
    ui.render_users(users)


def _handle_show_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    ui.render_user(tracker.get_user(args.user))


def _handle_update_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    updates: dict[str, Any] = {}
    if args.name is not None:
        updates["name"] = args.name
    if args.email is not None:
        updates["email"] = args.email
    if not updates:
        raise ValidationError("Provide at least one field to update: --name or --email.")
    user = tracker.update_user(args.user, **updates)
    tracker.save()
    ui.success(f"Updated user {user.name} ({user.id}).")


def _handle_delete_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    target = tracker.get_user(args.user)
    owned_count = len(target.projects)
    deleted = tracker.delete_user(args.user, cascade=args.cascade)
    tracker.save()
    if args.cascade and owned_count:
        ui.success(
            f"Deleted user {deleted.name} ({deleted.id}) and {owned_count} owned project(s)."
        )
    else:
        ui.success(f"Deleted user {deleted.name} ({deleted.id}).")


# ----------------------------------------------------------------------
# Project command handlers
# ----------------------------------------------------------------------
def _handle_add_project(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    project = tracker.add_project(
        args.user,
        args.title,
        description=args.description or "",
        due_date=args.due_date,
    )
    tracker.save()
    ui.success(f"Added project '{project.title}' ({project.id}) for {project.owner.name}.")


def _handle_list_projects(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    projects = tracker.list_projects(user=args.user, status=args.status, search=args.search)
    if not projects:
        if args.user is not None or args.status is not None or args.search is not None:
            ui.info("No projects match those filters.")
        else:
            ui.info("No projects yet.")
            ui.hint('Add one with: project-tracker add-project --user "Alex" --title "CLI Tool"')
        return
    if args.user is not None:
        owner = tracker.get_user(args.user)
        title = f"Projects for {owner.name}"
    elif args.search is not None:
        title = f'Projects matching "{args.search.strip()}"'
    elif args.status is not None:
        title = f"{STATUS_LABELS[args.status]} projects"
    else:
        title = "Projects"
    ui.render_projects(projects, title=Text(title))


def _handle_search_projects(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    projects = tracker.search_projects(args.query, user=args.user, status=args.status)
    if not projects:
        scope = ""
        if args.user is not None:
            scope = f" for {tracker.get_user(args.user).name}"
        ui.info(f'No projects matched "{args.query.strip()}"{scope}.')
        ui.hint("Try a shorter or different search term.")
        return
    ui.render_projects(projects, title=Text(f'Search results for "{args.query.strip()}"'))


def _handle_show_project(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    ui.render_project(tracker.get_project(args.project, user=args.user))


def _handle_update_project(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    updates: dict[str, Any] = {}
    if args.title is not None:
        updates["title"] = args.title
    if args.description is not None:
        updates["description"] = args.description
    if args.status is not None:
        updates["status"] = args.status
    if args.clear_due_date:
        updates["due_date"] = None
    elif args.due_date is not None:
        updates["due_date"] = args.due_date
    if not updates:
        raise ValidationError(
            "Provide at least one field to update: --title, --description, --status, "
            "--due-date, or --clear-due-date."
        )
    project = tracker.update_project(args.project, user=args.user, **updates)
    tracker.save()
    ui.success(f"Updated project '{project.title}' ({project.id}).")


def _handle_delete_project(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    target = tracker.get_project(args.project, user=args.user)
    title, project_id, task_count = target.title, target.id, target.total_tasks
    tracker.delete_project(args.project, user=args.user, force=args.force)
    tracker.save()
    if task_count:
        ui.success(
            f"Deleted project '{title}' ({project_id}) and its {task_count} task(s)."
        )
    else:
        ui.success(f"Deleted project '{title}' ({project_id}).")


# ----------------------------------------------------------------------
# Task command handlers
# ----------------------------------------------------------------------
def _handle_add_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    task = tracker.add_task(
        args.project,
        args.title,
        description=args.description or "",
        priority=args.priority,
        due_date=args.due_date,
        assignees=args.assign,
    )
    tracker.save()
    message = f"Added task '{task.title}' ({task.id}) to project '{task.project.title}'."
    if task.assignees:
        names = ", ".join(user.name for user in task.assignees)
        message += f" Assigned to {names}."
    ui.success(message)


def _handle_list_tasks(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    tasks = tracker.list_tasks(
        project=args.project,
        assignee=args.assignee,
        status=args.status,
        priority=args.priority,
        search=args.search,
    )
    if not tasks:
        has_filters = any(
            value is not None
            for value in (args.project, args.assignee, args.status, args.priority, args.search)
        )
        if has_filters:
            ui.info("No tasks match those filters.")
        else:
            ui.info("No tasks yet.")
            ui.hint('Add one with: project-tracker add-task --project "CLI Tool" --title "First task"')
        return
    if args.project is not None:
        parent = tracker.get_project(args.project)
        title = f"Tasks in {parent.title}"
    elif args.assignee is not None:
        contributor = tracker.get_user(args.assignee)
        title = f"Tasks assigned to {contributor.name}"
    elif args.search is not None:
        title = f'Tasks matching "{args.search.strip()}"'
    else:
        title = "Tasks"
    ui.render_tasks(tasks, title=Text(title))


def _handle_show_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    ui.render_task(tracker.get_task(args.task, project=args.project))


def _handle_update_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    updates: dict[str, Any] = {}
    if args.title is not None:
        updates["title"] = args.title
    if args.description is not None:
        updates["description"] = args.description
    if args.priority is not None:
        updates["priority"] = args.priority
    if args.status is not None:
        updates["status"] = args.status
    if args.clear_due_date:
        updates["due_date"] = None
    elif args.due_date is not None:
        updates["due_date"] = args.due_date
    if not updates:
        raise ValidationError(
            "Provide at least one field to update: --title, --description, --priority, "
            "--status, --due-date, or --clear-due-date."
        )
    task = tracker.update_task(args.task, project=args.project, **updates)
    tracker.save()
    ui.success(f"Updated task '{task.title}' ({task.id}).")


def _handle_complete_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    task, changed = tracker.complete_task(args.task, project=args.project)
    if not changed:
        ui.info(f"Task '{task.title}' ({task.id}) is already complete.")
        return
    tracker.save()
    ui.success(f"Completed task '{task.title}' ({task.id}).")
    project = task.project
    if project.open_tasks == 0 and project.status == "active":
        ui.hint(
            f"All tasks in '{project.title}' are done. "
            f"Mark the project completed with: project-tracker update-project {project.id} --status completed"
        )


def _handle_reopen_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    task, changed = tracker.reopen_task(args.task, project=args.project)
    if not changed:
        ui.info(f"Task '{task.title}' ({task.id}) is not completed; nothing to reopen.")
        return
    tracker.save()
    ui.success(f"Reopened task '{task.title}' ({task.id}).")


def _handle_delete_task(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    target = tracker.get_task(args.task, project=args.project)
    title, task_id, project_title = target.title, target.id, target.project.title
    tracker.delete_task(args.task, project=args.project)
    tracker.save()
    ui.success(f"Deleted task '{title}' ({task_id}) from project '{project_title}'.")


def _handle_assign_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    contributor = tracker.get_user(args.user)
    task = tracker.assign_user(args.task, args.user, project=args.project)
    tracker.save()
    ui.success(f"Assigned {contributor.name} to task '{task.title}' ({task.id}).")


def _handle_unassign_user(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    contributor = tracker.get_user(args.user)
    task = tracker.unassign_user(args.task, args.user, project=args.project)
    tracker.save()
    ui.success(f"Unassigned {contributor.name} from task '{task.title}' ({task.id}).")


def _handle_dashboard(args: argparse.Namespace, tracker: ProjectTracker, ui: ConsoleUI) -> None:
    ui.render_dashboard(tracker.dashboard_stats())


Handler = Callable[[argparse.Namespace, ProjectTracker, ConsoleUI], None]


def main(argv: Sequence[str] | None = None, *, ui: ConsoleUI | None = None) -> int:
    """Run the CLI and return a process exit code.

    ``argv`` and ``ui`` can be injected by tests. Expected domain and storage
    errors are reported as friendly messages with exit code 1.
    """

    parser = build_parser()
    args = parser.parse_args(argv)
    interface = ui or ConsoleUI()
    data_file = args.data_file or os.environ.get(DATA_FILE_ENV) or DEFAULT_DATA_FILE
    tracker = None
    try:
        tracker = ProjectTracker.load(JsonStorage(data_file))
        handler: Handler = args.handler
        handler(args, tracker, interface)
        return 0
    except TrackerError as exc:
        interface.error(str(exc))
        return 1
    except KeyboardInterrupt:
        interface.warning("Operation cancelled.")
        return 130
