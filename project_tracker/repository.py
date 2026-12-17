"""In-memory aggregate and application service for the project tracker.

``ProjectTracker`` coordinates users, projects, and tasks, enforces
cross-entity rules (unique names, ownership, assignments), resolves friendly
identifiers, and persists state through :class:`JsonStorage`.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable

from project_tracker.exceptions import (
    AmbiguousError,
    ConflictError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from project_tracker.models import (
    PROJECT_STATUSES,
    TASK_PRIORITIES,
    TASK_STATUSES,
    USER_ROLES,
    Admin,
    Project,
    Task,
    User,
)
from project_tracker.storage import JsonStorage
from project_tracker.utils import (
    parse_due_date,
    validate_choice,
    validate_email,
    validate_optional_text,
    validate_required_text,
)

SCHEMA_VERSION = 1
_UNSET: Any = object()


class ProjectTracker:
    """Aggregate root that owns all users, projects, and tasks."""

    SCHEMA_VERSION = SCHEMA_VERSION

    def __init__(self, storage: JsonStorage | None = None) -> None:
        self._storage = storage
        self._users: dict[str, User] = {}
        self._projects: dict[str, Project] = {}
        self._tasks: dict[str, Task] = {}
        self._sequences: dict[str, int] = {"U": 0, "P": 0, "T": 0}

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    @classmethod
    def load(cls, storage: JsonStorage) -> ProjectTracker:
        """Load tracker state from storage, returning an empty tracker if absent."""

        data = storage.load()
        tracker = cls(storage)
        if data is not None:
            tracker._hydrate(data)
        return tracker

    def _hydrate(self, data: dict[str, Any]) -> None:
        version = data.get("schema_version")
        if version is None:
            raise StorageError(
                f"Data file is missing 'schema_version'. Expected version {self.SCHEMA_VERSION}."
            )
        if version != self.SCHEMA_VERSION:
            raise StorageError(
                f"Unsupported data schema version {version!r}. "
                f"This version of Project Tracker supports schema version {self.SCHEMA_VERSION}."
            )
        for section in ("users", "projects", "tasks"):
            if section not in data or not isinstance(data[section], list):
                raise StorageError(f"Data file must contain a '{section}' list.")

        for record in data["users"]:
            try:
                user = User.from_dict(record)
            except ValidationError as exc:
                raise StorageError(f"Invalid user record: {exc}") from exc
            if user.id in self._users:
                raise StorageError(f"Duplicate user ID '{user.id}' in data file.")
            if any(existing.name.casefold() == user.name.casefold() for existing in self._users.values()):
                raise StorageError(f"Duplicate user name '{user.name}' in data file.")
            if user.email and any(existing.email == user.email for existing in self._users.values()):
                raise StorageError(f"Duplicate user email '{user.email}' in data file.")
            self._users[user.id] = user
            self._bump_sequence("U", user.id)

        for record in data["projects"]:
            if not isinstance(record, dict):
                raise StorageError("Invalid project record: Project record must be a JSON object.")
            project_id = record.get("id", "<unknown>")
            owner_id = record.get("owner_id")
            owner = self._users.get(owner_id) if isinstance(owner_id, str) else None
            if owner is None:
                raise StorageError(
                    f"Project '{project_id}' references unknown owner '{owner_id}'."
                )
            try:
                project = Project.from_dict(record, owner)
            except ValidationError as exc:
                raise StorageError(f"Invalid project record '{project_id}': {exc}") from exc
            if project.id in self._projects:
                raise StorageError(f"Duplicate project ID '{project.id}' in data file.")
            if any(
                existing.owner is owner and existing.title.casefold() == project.title.casefold()
                for existing in self._projects.values()
            ):
                raise StorageError(
                    f"User '{owner.name}' has duplicate project title '{project.title}' in data file."
                )
            self._projects[project.id] = project
            self._bump_sequence("P", project.id)

        for record in data["tasks"]:
            if not isinstance(record, dict):
                raise StorageError("Invalid task record: Task record must be a JSON object.")
            task_id = record.get("id", "<unknown>")
            project_id = record.get("project_id")
            project = self._projects.get(project_id) if isinstance(project_id, str) else None
            if project is None:
                raise StorageError(
                    f"Task '{task_id}' references unknown project '{project_id}'."
                )
            try:
                task = Task.from_dict(record, project, self._users)
            except ValidationError as exc:
                raise StorageError(f"Invalid task record '{task_id}': {exc}") from exc
            if task.id in self._tasks:
                raise StorageError(f"Duplicate task ID '{task.id}' in data file.")
            if any(
                existing is not task and existing.title.casefold() == task.title.casefold()
                for existing in project.tasks
            ):
                raise StorageError(
                    f"Project '{project.title}' has duplicate task title '{task.title}' in data file."
                )
            self._tasks[task.id] = task
            self._bump_sequence("T", task.id)

    def _bump_sequence(self, prefix: str, entity_id: str) -> None:
        parts = entity_id.split("-")
        if len(parts) == 2 and parts[0] == prefix and parts[1].isdigit():
            self._sequences[prefix] = max(self._sequences[prefix], int(parts[1]))

    def _next_id(self, prefix: str) -> str:
        all_ids = set(self._users) | set(self._projects) | set(self._tasks)
        while True:
            self._sequences[prefix] += 1
            candidate = f"{prefix}-{self._sequences[prefix]:04d}"
            if candidate not in all_ids:
                return candidate

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "users": [user.to_dict() for user in self._users.values()],
            "projects": [project.to_dict() for project in self._projects.values()],
            "tasks": [task.to_dict() for task in self._tasks.values()],
        }

    def save(self) -> None:
        """Persist the current state when the tracker has storage attached."""

        if self._storage is not None:
            self._storage.save(self.to_dict())

    # ------------------------------------------------------------------
    # Read-only collections
    # ------------------------------------------------------------------
    @property
    def users(self) -> tuple[User, ...]:
        return tuple(self._users.values())

    @property
    def projects(self) -> tuple[Project, ...]:
        return tuple(self._projects.values())

    @property
    def tasks(self) -> tuple[Task, ...]:
        return tuple(self._tasks.values())

    # ------------------------------------------------------------------
    # Identifier resolution
    # ------------------------------------------------------------------
    @staticmethod
    def _clean_identifier(identifier: Any, label: str) -> str:
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValidationError(f"{label} identifier cannot be empty.")
        return identifier.strip()

    @staticmethod
    def _ambiguity_message(label: str, identifier: str, matches: list[Any], hint: str) -> str:
        listed = "; ".join(item.summary() for item in matches[:5])
        if len(matches) > 5:
            listed += f"; and {len(matches) - 5} more"
        return f"{label} '{identifier}' is ambiguous. It matches: {listed}.{hint}"

    def _match(
        self,
        items: list[Any],
        identifier: Any,
        keys: Any,
        *,
        label: str,
        hint: str,
    ) -> Any:
        cleaned = self._clean_identifier(identifier, label)
        folded = cleaned.casefold()

        for item in items:
            if item.id.casefold() == folded:
                return item

        def item_keys(item: Any) -> list[str]:
            return [key for key in keys(item) if key]

        exact = [item for item in items if any(folded == key.casefold() for key in item_keys(item))]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            raise AmbiguousError(self._ambiguity_message(label, cleaned, exact, hint))

        partial = [
            item for item in items if any(folded in key.casefold() for key in item_keys(item))
        ]
        if len(partial) == 1:
            return partial[0]
        if len(partial) > 1:
            raise AmbiguousError(self._ambiguity_message(label, cleaned, partial, hint))
        raise NotFoundError(f"{label} '{cleaned}' was not found.{hint}")

    def get_user(self, identifier: Any) -> User:
        """Resolve a user by ID, name, email, or unique partial match."""

        return self._match(
            list(self._users.values()),
            identifier,
            lambda user: [user.name, user.email or "", user.id],
            label="User",
            hint=" Use the user's ID or full name.",
        )

    def get_project(self, identifier: Any, *, user: Any = None) -> Project:
        """Resolve a project, optionally scoped to the projects owned by ``user``."""

        items = list(self._projects.values())
        if user is not None:
            owner = self.get_user(user)
            items = [project for project in items if project.owner is owner]
            hint = f" Check the project title or owner '{owner.name}'."
        else:
            hint = " Use a project ID, or add --user to narrow the search by owner."
        return self._match(
            items,
            identifier,
            lambda project: [project.title, project.id],
            label="Project",
            hint=hint,
        )

    def get_task(self, identifier: Any, *, project: Any = None) -> Task:
        """Resolve a task by ID or title, optionally scoped to one project."""

        if project is not None:
            parent = self.get_project(project)
            items = list(parent.tasks)
            hint = f" Check the task title in project '{parent.title}'."
        else:
            items = list(self._tasks.values())
            hint = " Use a task ID, or add --project to narrow the search."
        return self._match(
            items,
            identifier,
            lambda task: [task.title, task.id],
            label="Task",
            hint=hint,
        )

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def add_user(
        self,
        name: str,
        email: str | None = None,
        role: str = "member",
    ) -> User:
        clean_name = validate_required_text(name, "User name", max_length=60)
        clean_email = validate_email(email)
        clean_role = validate_choice(role, "Role", USER_ROLES)

        if any(user.name.casefold() == clean_name.casefold() for user in self._users.values()):
            raise ConflictError(f"A user named '{clean_name}' already exists.")
        if clean_email and any(user.email == clean_email for user in self._users.values()):
            raise ConflictError(f"A user with email '{clean_email}' already exists.")

        user_id = self._next_id("U")
        user_cls = Admin if clean_role == "admin" else User
        user = user_cls(user_id, clean_name, clean_email)
        self._users[user.id] = user
        return user

    def update_user(
        self,
        user: Any,
        *,
        name: Any = _UNSET,
        email: Any = _UNSET,
    ) -> User:
        target = self.get_user(user)
        new_name = _UNSET
        new_email = _UNSET

        if name is not _UNSET:
            new_name = validate_required_text(name, "User name", max_length=60)
            if any(
                other.id != target.id and other.name.casefold() == new_name.casefold()
                for other in self._users.values()
            ):
                raise ConflictError(f"A user named '{new_name}' already exists.")
        if email is not _UNSET:
            new_email = validate_email(email)
            if new_email and any(
                other.id != target.id and other.email == new_email
                for other in self._users.values()
            ):
                raise ConflictError(f"A user with email '{new_email}' already exists.")

        if new_name is not _UNSET:
            target.name = new_name
        if new_email is not _UNSET:
            target.email = new_email
        if new_name is not _UNSET or new_email is not _UNSET:
            target.touch()
        return target

    def delete_user(self, user: Any, *, cascade: bool = False) -> User:
        target = self.get_user(user)
        owned_projects = list(target.projects)
        if owned_projects and not cascade:
            titles = ", ".join(f"'{project.title}'" for project in owned_projects)
            raise ConflictError(
                f"User '{target.name}' owns {len(owned_projects)} project(s): {titles}. "
                "Re-run with --cascade to delete the user and those projects."
            )

        for project in owned_projects:
            self.delete_project(project.id, force=True)

        remaining_assignments = [
            task for task in self._tasks.values() if any(a.id == target.id for a in task.assignees)
        ]
        for task in remaining_assignments:
            task.unassign(target)

        self._users.pop(target.id)
        return target

    def list_users(self) -> list[User]:
        return sorted(self._users.values(), key=lambda user: (user.name.casefold(), user.id))

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    def add_project(
        self,
        user: Any,
        title: str,
        description: str = "",
        due_date: str | date | None = None,
    ) -> Project:
        owner = self.get_user(user)
        clean_title = validate_required_text(title, "Project title", max_length=100)
        clean_description = validate_optional_text(description, "Project description", max_length=1000)
        clean_due_date = parse_due_date(due_date)

        if any(
            project.owner is owner and project.title.casefold() == clean_title.casefold()
            for project in self._projects.values()
        ):
            raise ConflictError(
                f"User '{owner.name}' already has a project titled '{clean_title}'."
            )

        project_id = self._next_id("P")
        project = Project(
            project_id,
            clean_title,
            owner,
            description=clean_description,
            due_date=clean_due_date,
        )
        self._projects[project.id] = project
        return project

    def update_project(
        self,
        project: Any,
        *,
        user: Any = None,
        title: Any = _UNSET,
        description: Any = _UNSET,
        status: Any = _UNSET,
        due_date: Any = _UNSET,
    ) -> Project:
        target = self.get_project(project, user=user)
        new_title = _UNSET
        new_description = _UNSET
        new_status = _UNSET
        new_due_date = _UNSET

        if title is not _UNSET:
            new_title = validate_required_text(title, "Project title", max_length=100)
            if any(
                other.id != target.id
                and other.owner is target.owner
                and other.title.casefold() == new_title.casefold()
                for other in self._projects.values()
            ):
                raise ConflictError(
                    f"User '{target.owner.name}' already has a project titled '{new_title}'."
                )
        if description is not _UNSET:
            new_description = validate_optional_text(
                description, "Project description", max_length=1000
            )
        if status is not _UNSET:
            new_status = validate_choice(status, "Status", PROJECT_STATUSES)
        if due_date is not _UNSET:
            new_due_date = parse_due_date(due_date)

        changed = False
        if new_title is not _UNSET:
            target.title = new_title
            changed = True
        if new_description is not _UNSET:
            target.description = new_description
            changed = True
        if new_status is not _UNSET:
            target.status = new_status
            changed = True
        if new_due_date is not _UNSET:
            target.due_date = new_due_date
            changed = True
        if changed:
            target.touch()
        return target

    def delete_project(
        self,
        project: Any,
        *,
        user: Any = None,
        force: bool = False,
    ) -> Project:
        target = self.get_project(project, user=user)
        if target.tasks and not force:
            raise ConflictError(
                f"Project '{target.title}' still has {len(target.tasks)} task(s). "
                "Re-run with --force to delete the project and its tasks."
            )
        for task in list(target.tasks):
            self._tasks.pop(task.id, None)
        target.detach()
        self._projects.pop(target.id)
        return target

    @staticmethod
    def _project_matches(project: Project, terms: list[str]) -> bool:
        parts = [
            project.id,
            project.title,
            project.description,
            project.owner.name,
            project.owner.email or "",
        ]
        for task in project.tasks:
            parts.extend([task.id, task.title, task.description])
            parts.extend(user.name for user in task.assignees)
        haystack = "\n".join(parts).casefold()
        return all(term in haystack for term in terms)

    def list_projects(
        self,
        *,
        user: Any = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[Project]:
        """List projects with optional owner, status, and full-text filters."""

        items = list(self._projects.values())
        if user is not None:
            owner = self.get_user(user)
            items = [project for project in items if project.owner is owner]
        if status is not None:
            clean_status = validate_choice(status, "Status", PROJECT_STATUSES)
            items = [project for project in items if project.status == clean_status]
        if search is not None:
            if not isinstance(search, str):
                raise ValidationError("Search query must be text.")
            terms = search.casefold().split()
            if terms:
                items = [project for project in items if self._project_matches(project, terms)]
        return items

    def search_projects(
        self,
        query: str,
        *,
        user: Any = None,
        status: str | None = None,
    ) -> list[Project]:
        """Search project titles, descriptions, owners, and task text."""

        if not isinstance(query, str) or not query.strip():
            raise ValidationError("Search query cannot be empty.")
        return self.list_projects(user=user, status=status, search=query)

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    def add_task(
        self,
        project: Any,
        title: str,
        *,
        description: str = "",
        priority: str = "medium",
        due_date: str | date | None = None,
        assignees: Iterable[Any] | None = None,
    ) -> Task:
        parent = self.get_project(project)
        clean_title = validate_required_text(title, "Task title", max_length=120)
        clean_description = validate_optional_text(description, "Task description", max_length=1000)
        clean_priority = validate_choice(priority, "Priority", TASK_PRIORITIES)
        clean_due_date = parse_due_date(due_date)

        if any(task.title.casefold() == clean_title.casefold() for task in parent.tasks):
            raise ConflictError(
                f"Project '{parent.title}' already has a task titled '{clean_title}'."
            )

        resolved_assignees: list[User] = []
        for assignee in assignees or ():
            contributor = self.get_user(assignee)
            if any(existing.id == contributor.id for existing in resolved_assignees):
                raise ValidationError(
                    f"User '{contributor.name}' was listed more than once for the new task."
                )
            resolved_assignees.append(contributor)

        task_id = self._next_id("T")
        task = Task(
            task_id,
            clean_title,
            parent,
            description=clean_description,
            priority=clean_priority,
            due_date=clean_due_date,
            assignees=resolved_assignees,
        )
        self._tasks[task.id] = task
        parent.touch()
        return task

    def update_task(
        self,
        task: Any,
        *,
        project: Any = None,
        title: Any = _UNSET,
        description: Any = _UNSET,
        priority: Any = _UNSET,
        due_date: Any = _UNSET,
        status: Any = _UNSET,
    ) -> Task:
        target = self.get_task(task, project=project)
        new_title = _UNSET
        new_description = _UNSET
        new_priority = _UNSET
        new_due_date = _UNSET
        new_status = _UNSET

        if title is not _UNSET:
            new_title = validate_required_text(title, "Task title", max_length=120)
            if any(
                other.id != target.id and other.title.casefold() == new_title.casefold()
                for other in target.project.tasks
            ):
                raise ConflictError(
                    f"Project '{target.project.title}' already has a task titled '{new_title}'."
                )
        if description is not _UNSET:
            new_description = validate_optional_text(
                description, "Task description", max_length=1000
            )
        if priority is not _UNSET:
            new_priority = validate_choice(priority, "Priority", TASK_PRIORITIES)
        if due_date is not _UNSET:
            new_due_date = parse_due_date(due_date)
        if status is not _UNSET:
            new_status = validate_choice(status, "Task status", TASK_STATUSES)

        changed = False
        if new_title is not _UNSET:
            target.title = new_title
            changed = True
        if new_description is not _UNSET:
            target.description = new_description
            changed = True
        if new_priority is not _UNSET:
            target.priority = new_priority
            changed = True
        if new_due_date is not _UNSET:
            target.due_date = new_due_date
            changed = True
        if new_status is not _UNSET:
            target.status = new_status
            changed = True
        if changed:
            target.touch()
        return target

    def delete_task(self, task: Any, *, project: Any = None) -> Task:
        target = self.get_task(task, project=project)
        self._tasks.pop(target.id)
        target.detach()
        return target

    def complete_task(self, task: Any, *, project: Any = None) -> tuple[Task, bool]:
        """Mark a task done and report whether its state changed."""

        target = self.get_task(task, project=project)
        changed = target.mark_complete()
        return target, changed

    def reopen_task(self, task: Any, *, project: Any = None) -> tuple[Task, bool]:
        """Move a completed task back to ``todo`` and report whether it changed."""

        target = self.get_task(task, project=project)
        changed = target.reopen()
        return target, changed

    def assign_user(self, task: Any, user: Any, *, project: Any = None) -> Task:
        target = self.get_task(task, project=project)
        contributor = self.get_user(user)
        target.assign(contributor)
        return target

    def unassign_user(self, task: Any, user: Any, *, project: Any = None) -> Task:
        target = self.get_task(task, project=project)
        contributor = self.get_user(user)
        target.unassign(contributor)
        return target

    @staticmethod
    def _task_matches(task: Task, terms: list[str]) -> bool:
        parts = [task.id, task.title, task.description, task.project.title, task.project.id]
        for user in task.assignees:
            parts.extend([user.name, user.email or ""])
        haystack = "\n".join(parts).casefold()
        return all(term in haystack for term in terms)

    def list_tasks(
        self,
        *,
        project: Any = None,
        assignee: Any = None,
        status: str | None = None,
        priority: str | None = None,
        search: str | None = None,
    ) -> list[Task]:
        """List tasks with optional project, assignee, status, priority, and text filters."""

        items = list(self._tasks.values())
        if project is not None:
            parent = self.get_project(project)
            items = [task for task in items if task.project is parent]
        if assignee is not None:
            contributor = self.get_user(assignee)
            items = [
                task for task in items if any(user.id == contributor.id for user in task.assignees)
            ]
        if status is not None:
            clean_status = validate_choice(status, "Task status", (*TASK_STATUSES, "open"))
            if clean_status == "open":
                items = [task for task in items if not task.is_done]
            else:
                items = [task for task in items if task.status == clean_status]
        if priority is not None:
            clean_priority = validate_choice(priority, "Priority", TASK_PRIORITIES)
            items = [task for task in items if task.priority == clean_priority]
        if search is not None:
            if not isinstance(search, str):
                raise ValidationError("Search query must be text.")
            terms = search.casefold().split()
            if terms:
                items = [task for task in items if self._task_matches(task, terms)]
        return items

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    def dashboard_stats(self) -> dict[str, Any]:
        """Compute headline metrics and per-user workload for the dashboard."""

        users = list(self._users.values())
        projects = list(self._projects.values())
        tasks = list(self._tasks.values())

        workload: list[dict[str, Any]] = []
        for user in sorted(users, key=lambda item: item.name.casefold()):
            assigned = [
                task for task in tasks if any(person.id == user.id for person in task.assignees)
            ]
            workload.append(
                {
                    "id": user.id,
                    "name": user.name,
                    "role": user.role,
                    "owned_projects": len(user.projects),
                    "assigned_tasks": len(assigned),
                    "completed_tasks": sum(1 for task in assigned if task.is_done),
                }
            )

        done_tasks = sum(1 for task in tasks if task.is_done)
        return {
            "users_total": len(users),
            "admins_total": sum(1 for user in users if user.can_manage_users),
            "projects_total": len(projects),
            "projects_active": sum(1 for project in projects if project.status == "active"),
            "projects_completed": sum(1 for project in projects if project.status == "completed"),
            "projects_archived": sum(1 for project in projects if project.status == "archived"),
            "tasks_total": len(tasks),
            "tasks_todo": sum(1 for task in tasks if task.status == "todo"),
            "tasks_in_progress": sum(1 for task in tasks if task.status == "in_progress"),
            "tasks_done": done_tasks,
            "tasks_open": len(tasks) - done_tasks,
            "tasks_overdue": sum(1 for task in tasks if task.is_overdue),
            "tasks_unassigned": sum(1 for task in tasks if not task.assignees),
            "completion_rate": round(done_tasks * 100 / len(tasks)) if tasks else 0,
            "workload": workload,
        }
