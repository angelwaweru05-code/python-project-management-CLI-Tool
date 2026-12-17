"""Rich-powered terminal presentation layer.

All rendering lives here so CLI handlers stay focused on parsing arguments and
calling the tracker service. Dynamic text is wrapped in ``Text`` objects so
names containing square brackets can never be mistaken for Rich markup.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from rich import box
from rich.console import Console, Group, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from project_tracker.models import Project, Task, User
from project_tracker.utils import format_date, format_datetime

STATUS_LABELS = {
    "active": "Active",
    "completed": "Completed",
    "archived": "Archived",
    "todo": "To do",
    "in_progress": "In progress",
    "done": "Done",
}

STATUS_STYLES = {
    "active": "bold cyan",
    "completed": "bold green",
    "archived": "dim",
    "todo": "white",
    "in_progress": "bold yellow",
    "done": "bold green",
}

PRIORITY_STYLES = {
    "low": "dim",
    "medium": "cyan",
    "high": "bold yellow",
    "critical": "bold red",
}

ROLE_STYLES = {"admin": "bold magenta", "member": "cyan"}


class ConsoleUI:
    """Render tracker data and status messages to the terminal."""

    def __init__(self, console: Console | None = None) -> None:
        if console is None:
            self.console = Console(highlight=False)
            self.err_console = Console(stderr=True, highlight=False)
        else:
            # Sharing one console keeps captured test output in a single place.
            self.console = console
            self.err_console = console

    # ------------------------------------------------------------------
    # Status messages
    # ------------------------------------------------------------------
    def success(self, message: str) -> None:
        self.console.print(Text.assemble(("✓ ", "bold green"), (message, "")))

    def info(self, message: str) -> None:
        self.console.print(Text.assemble(("• ", "cyan"), (message, "")))

    def hint(self, message: str) -> None:
        self.console.print(Text(message, style="dim"))

    def warning(self, message: str) -> None:
        self.console.print(Text.assemble(("! ", "bold yellow"), (message, "yellow")))

    def error(self, message: str) -> None:
        self.err_console.print(Text.assemble(("Error: ", "bold red"), (message, "red")))

    # ------------------------------------------------------------------
    # Building blocks
    # ------------------------------------------------------------------
    @staticmethod
    def _title(title: str | Text) -> Text:
        return title if isinstance(title, Text) else Text(title, style="bold")

    def _table(self, title: str | Text, columns: Sequence[tuple[str, dict[str, Any]]]) -> Table:
        table = Table(
            title=self._title(title),
            title_justify="left",
            header_style="bold cyan",
            box=box.SIMPLE_HEAVY,
            pad_edge=False,
            show_lines=False,
        )
        for header, options in columns:
            table.add_column(header, **options)
        return table

    @staticmethod
    def _detail_line(label: str, value: Any, style: str = "") -> Text:
        line = Text()
        line.append(f"{label}: ", style="bold")
        line.append(str(value), style=style)
        return line

    def _panel(self, title: str, lines: Iterable[RenderableType], *, border_style: str = "cyan") -> Panel:
        return Panel(
            Group(*lines),
            title=Text(title, style="bold"),
            title_align="left",
            border_style=border_style,
            padding=(1, 2),
        )

    @staticmethod
    def _due_text(due_date: Any, *, overdue: bool) -> Text:
        label = format_date(due_date)
        if overdue:
            label = f"{label} (overdue)"
            return Text(label, style="bold red")
        return Text(label)

    # ------------------------------------------------------------------
    # Collection tables
    # ------------------------------------------------------------------
    def render_users(self, users: Sequence[User]) -> None:
        table = self._table(
            f"Users ({len(users)})",
            [
                ("ID", {"no_wrap": True, "style": "dim"}),
                ("Name", {"style": "bold", "overflow": "fold"}),
                ("Email", {"overflow": "fold"}),
                ("Role", {"no_wrap": True}),
                ("Projects", {"justify": "right", "no_wrap": True}),
                ("Created", {"no_wrap": True}),
            ],
        )
        for user in users:
            table.add_row(
                Text(user.id),
                Text(user.name),
                Text(user.email or "—", style="dim" if not user.email else ""),
                Text(user.role.title(), style=ROLE_STYLES.get(user.role, "")),
                Text(str(len(user.projects))),
                Text(format_date(user.created_at.date())),
            )
        self.console.print(table)

    def render_projects(self, projects: Sequence[Project], title: str | Text = "Projects") -> None:
        table = self._table(
            title,
            [
                ("ID", {"no_wrap": True, "style": "dim"}),
                ("Title", {"style": "bold", "overflow": "fold"}),
                ("Owner", {"overflow": "fold"}),
                ("Status", {"overflow": "fold"}),
                ("Progress", {"no_wrap": True}),
                ("Due", {"overflow": "fold"}),
            ],
        )
        for project in projects:
            if project.total_tasks == 0:
                progress = Text("No tasks", style="dim")
            else:
                progress_style = (
                    "green" if project.progress_percent == 100 else "yellow" if project.progress_percent else "dim"
                )
                progress = Text(
                    f"{project.completed_tasks}/{project.total_tasks} ({project.progress_percent}%)",
                    style=progress_style,
                )
            table.add_row(
                Text(project.id),
                Text(project.title),
                Text(project.owner.name),
                Text(STATUS_LABELS[project.status], style=STATUS_STYLES[project.status]),
                progress,
                self._due_text(project.due_date, overdue=project.is_overdue),
            )
        self.console.print(table)

    def render_tasks(self, tasks: Sequence[Task], title: str | Text = "Tasks") -> None:
        table = self._table(
            title,
            [
                ("ID", {"no_wrap": True, "style": "dim"}),
                ("Title", {"style": "bold", "overflow": "fold"}),
                ("Project", {"overflow": "fold"}),
                ("Status", {"overflow": "fold"}),
                ("Priority", {"overflow": "fold"}),
                ("Assignees", {"overflow": "fold"}),
                ("Due", {"overflow": "fold"}),
            ],
        )
        for task in tasks:
            assignees: Text
            if task.assignees:
                assignees = Text(", ".join(user.name for user in task.assignees))
            else:
                assignees = Text("Unassigned", style="dim italic")
            table.add_row(
                Text(task.id),
                Text(task.title),
                Text(task.project.title),
                Text(STATUS_LABELS[task.status], style=STATUS_STYLES[task.status]),
                Text(task.priority.title(), style=PRIORITY_STYLES[task.priority]),
                assignees,
                self._due_text(task.due_date, overdue=task.is_overdue),
            )
        self.console.print(table)

    # ------------------------------------------------------------------
    # Detail views
    # ------------------------------------------------------------------
    def render_user(self, user: User) -> None:
        lines: list[RenderableType] = [
            self._detail_line("ID", user.id),
            self._detail_line("Role", "Admin" if user.can_manage_users else "Member", style=ROLE_STYLES[user.role]),
            self._detail_line("Email", user.email or "—"),
            self._detail_line("Projects owned", len(user.projects)),
            self._detail_line("Created", format_datetime(user.created_at)),
            self._detail_line("Updated", format_datetime(user.updated_at)),
        ]
        self.console.print(self._panel(f"User · {user.name}", lines))

        projects = list(user.projects)
        if projects:
            self.render_projects(projects, title=Text(f"Projects owned by {user.name}"))
        else:
            self.info("No projects yet.")
            self.hint(
                f'Add one with: project-tracker add-project --user "{user.id}" --title "My Project"'
            )

    def render_project(self, project: Project) -> None:
        contributors = ", ".join(user.name for user in project.contributors) or "No contributors yet"
        progress = f"{project.completed_tasks}/{project.total_tasks} tasks complete ({project.progress_percent}%)"
        lines: list[RenderableType] = [
            self._detail_line("ID", project.id),
            self._detail_line("Owner", f"{project.owner.name} ({project.owner.id})"),
            self._detail_line(
                "Status", STATUS_LABELS[project.status], style=STATUS_STYLES[project.status]
            ),
            self._detail_line("Progress", progress),
            self._detail_line("Due", self._due_text(project.due_date, overdue=project.is_overdue)),
            self._detail_line("Contributors", contributors),
            self._detail_line("Created", format_datetime(project.created_at)),
            self._detail_line("Updated", format_datetime(project.updated_at)),
        ]
        if project.description:
            lines.extend([Text(""), self._detail_line("Description", project.description)])
        self.console.print(self._panel(f"Project · {project.title}", lines))

        tasks = list(project.tasks)
        if tasks:
            self.render_tasks(tasks, title=Text(f"Tasks in {project.title}"))
        else:
            self.info("No tasks yet.")
            self.hint(
                f'Add one with: project-tracker add-task --project "{project.id}" --title "First task"'
            )

    def render_task(self, task: Task) -> None:
        assignees = ", ".join(user.name for user in task.assignees) or "Unassigned"
        lines: list[RenderableType] = [
            self._detail_line("ID", task.id),
            self._detail_line("Project", f"{task.project.title} ({task.project.id})"),
            self._detail_line("Status", STATUS_LABELS[task.status], style=STATUS_STYLES[task.status]),
            self._detail_line("Priority", task.priority.title(), style=PRIORITY_STYLES[task.priority]),
            self._detail_line("Due", self._due_text(task.due_date, overdue=task.is_overdue)),
            self._detail_line("Assignees", assignees),
        ]
        if task.completed_at is not None:
            lines.append(self._detail_line("Completed", format_datetime(task.completed_at), style="green"))
        lines.extend(
            [
                self._detail_line("Created", format_datetime(task.created_at)),
                self._detail_line("Updated", format_datetime(task.updated_at)),
            ]
        )
        if task.description:
            lines.extend([Text(""), self._detail_line("Description", task.description)])
        self.console.print(self._panel(f"Task · {task.title}", lines))

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    def render_dashboard(self, stats: dict[str, Any]) -> None:
        summary = Table.grid(padding=(0, 3))
        summary.add_column(style="bold cyan", no_wrap=True)
        summary.add_column()
        admin_word = "admin" if stats["admins_total"] == 1 else "admins"
        summary.add_row("Users", f"{stats['users_total']} total ({stats['admins_total']} {admin_word})")
        summary.add_row(
            "Projects",
            f"{stats['projects_total']} total · {stats['projects_active']} active · "
            f"{stats['projects_completed']} completed · {stats['projects_archived']} archived",
        )
        summary.add_row(
            "Tasks",
            f"{stats['tasks_total']} total · {stats['tasks_done']} done · "
            f"{stats['tasks_open']} open ({stats['tasks_todo']} to do, {stats['tasks_in_progress']} in progress)",
        )
        summary.add_row(
            "Attention",
            f"{stats['tasks_overdue']} overdue · {stats['tasks_unassigned']} unassigned",
        )
        summary.add_row(
            "Completion",
            f"{stats['completion_rate']}% of tasks done ({stats['tasks_done']}/{stats['tasks_total']})",
        )
        self.console.print(
            self._panel("Dashboard", [summary], border_style="green"),
        )

        workload = stats["workload"]
        if not workload:
            self.info("No users yet. Add your first team member to see workload here.")
            return
        table = self._table(
            "Team workload",
            [
                ("User", {"style": "bold", "overflow": "fold"}),
                ("Role", {"no_wrap": True}),
                ("Owned Projects", {"justify": "right", "no_wrap": True}),
                ("Assigned Tasks", {"justify": "right", "no_wrap": True}),
                ("Completed Tasks", {"justify": "right", "no_wrap": True}),
            ],
        )
        for row in workload:
            table.add_row(
                Text(f"{row['name']} ({row['id']})"),
                Text(row["role"].title(), style=ROLE_STYLES.get(row["role"], "")),
                Text(str(row["owned_projects"])),
                Text(str(row["assigned_tasks"])),
                Text(str(row["completed_tasks"]), style="green" if row["completed_tasks"] else ""),
            )
        self.console.print(table)
