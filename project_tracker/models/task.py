"""Task entity belonging to a project and assignable to many users."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Iterable

from project_tracker.exceptions import ConflictError, NotFoundError, ValidationError
from project_tracker.models.base import Entity
from project_tracker.utils import (
    ensure_datetime,
    is_overdue,
    parse_due_date,
    serialize_datetime,
    utc_now,
    validate_choice,
    validate_optional_text,
    validate_required_text,
)

if TYPE_CHECKING:
    from project_tracker.models.project import Project
    from project_tracker.models.user import User

TASK_STATUSES = ("todo", "in_progress", "done")
TASK_PRIORITIES = ("low", "medium", "high", "critical")


class Task(Entity):
    """A unit of work inside a project.

    Tasks form a many-to-many relationship with users through ``assignees``:
    a task can have several contributors, and a user can contribute to tasks
    across multiple projects.
    """

    def __init__(
        self,
        entity_id: str,
        title: str,
        project: Project,
        *,
        description: str = "",
        status: str = "todo",
        priority: str = "medium",
        due_date: date | str | None = None,
        assignees: Iterable[User] = (),
        completed_at: datetime | str | None = None,
        created_at: datetime | str | None = None,
        updated_at: datetime | str | None = None,
    ) -> None:
        super().__init__(entity_id, created_at=created_at, updated_at=updated_at)
        self._title = validate_required_text(title, "Task title", max_length=120)
        self._description = validate_optional_text(description, "Task description", max_length=1000)
        self._status = validate_choice(status, "Task status", TASK_STATUSES)
        self._priority = validate_choice(priority, "Priority", TASK_PRIORITIES)
        self._due_date = parse_due_date(due_date)
        self._assignees: list[User] = []
        for user in assignees:
            if any(existing.id == user.id for existing in self._assignees):
                raise ValidationError(
                    f"User '{user.name}' is listed more than once for task '{self._title}'."
                )
            self._assignees.append(user)

        if self._status == "done":
            self._completed_at = (
                ensure_datetime(completed_at, "Completed at") if completed_at else self._updated_at
            )
        else:
            self._completed_at = None

        self._project: Project | None = project
        project._attach_task(self)

    @property
    def title(self) -> str:
        return self._title

    @title.setter
    def title(self, value: str) -> None:
        self._title = validate_required_text(value, "Task title", max_length=120)
        self.touch()

    @property
    def description(self) -> str:
        return self._description

    @description.setter
    def description(self, value: str | None) -> None:
        self._description = validate_optional_text(value, "Task description", max_length=1000)
        self.touch()

    @property
    def project(self) -> Project:
        if self._project is None:
            raise RuntimeError("This task has been detached from its project.")
        return self._project

    @property
    def status(self) -> str:
        return self._status

    @status.setter
    def status(self, value: str) -> None:
        normalized = validate_choice(value, "Task status", TASK_STATUSES)
        if normalized == self._status:
            return
        now = utc_now()
        self._status = normalized
        self._completed_at = now if normalized == "done" else None
        self._updated_at = now

    @property
    def priority(self) -> str:
        return self._priority

    @priority.setter
    def priority(self, value: str) -> None:
        self._priority = validate_choice(value, "Priority", TASK_PRIORITIES)
        self.touch()

    @property
    def due_date(self) -> date | None:
        return self._due_date

    @due_date.setter
    def due_date(self, value: date | str | None) -> None:
        self._due_date = parse_due_date(value)
        self.touch()

    @property
    def assignees(self) -> tuple[User, ...]:
        """Contributors assigned to this task, as an immutable snapshot."""

        return tuple(self._assignees)

    @property
    def completed_at(self) -> datetime | None:
        return self._completed_at

    @property
    def is_done(self) -> bool:
        return self._status == "done"

    @property
    def is_overdue(self) -> bool:
        return is_overdue(self._due_date, completed=self.is_done)

    def mark_complete(self) -> bool:
        """Mark the task done, returning ``False`` if it was already done."""

        if self.is_done:
            return False
        self.status = "done"
        return True

    def reopen(self) -> bool:
        """Move a completed task back to ``todo``.

        Returns ``False`` when the task was not completed in the first place.
        """

        if not self.is_done:
            return False
        self.status = "todo"
        return True

    def assign(self, user: User) -> None:
        """Add a contributor, rejecting duplicate assignments."""

        if any(existing.id == user.id for existing in self._assignees):
            raise ConflictError(f"User '{user.name}' is already assigned to task {self.id}.")
        self._assignees.append(user)
        self.touch()

    def unassign(self, user: User) -> None:
        """Remove a contributor, raising if they were not assigned."""

        for existing in self._assignees:
            if existing.id == user.id:
                self._assignees.remove(existing)
                self.touch()
                return
        raise NotFoundError(f"User '{user.name}' is not assigned to task {self.id}.")

    def detach(self) -> None:
        """Break relationships before the task is discarded."""

        if self._project is not None:
            self._project._detach_task(self)
            self._project = None
        self._assignees.clear()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project.id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "priority": self.priority,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "assignee_ids": [user.id for user in self._assignees],
            "completed_at": serialize_datetime(self._completed_at),
            **self._serialize_timestamps(),
        }

    def summary(self) -> str:
        project_label = self._project.title if self._project is not None else "no project"
        return f"{self.title} ({self.id}, project: {project_label})"

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        project: Project,
        users_by_id: dict[str, User],
    ) -> Task:
        if not isinstance(data, dict):
            raise ValidationError("Task record must be a JSON object.")
        missing = [field for field in ("id", "title") if not data.get(field)]
        if missing:
            raise ValidationError(f"Task record is missing required field(s): {', '.join(missing)}.")

        assignee_ids = data.get("assignee_ids", [])
        if not isinstance(assignee_ids, list):
            raise ValidationError(f"Task '{data['id']}' assignee_ids must be a list.")
        assignees: list[User] = []
        for user_id in assignee_ids:
            if not isinstance(user_id, str) or user_id not in users_by_id:
                raise ValidationError(
                    f"Task '{data['id']}' references unknown assignee '{user_id}'."
                )
            assignees.append(users_by_id[user_id])

        return cls(
            data["id"],
            data["title"],
            project,
            description=data.get("description") or "",
            status=data.get("status", "todo"),
            priority=data.get("priority", "medium"),
            due_date=data.get("due_date"),
            assignees=assignees,
            completed_at=data.get("completed_at"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
        )
