"""Project entity owned by a single user and containing many tasks."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from project_tracker.exceptions import ValidationError
from project_tracker.models.base import Entity
from project_tracker.utils import (
    is_overdue,
    parse_due_date,
    validate_choice,
    validate_optional_text,
    validate_required_text,
)

if TYPE_CHECKING:
    from project_tracker.models.task import Task
    from project_tracker.models.user import User

PROJECT_STATUSES = ("active", "completed", "archived")


class Project(Entity):
    """A project with one owner and zero or more tasks.

    The project keeps the authoritative task collection. Each task points back
    to its project, giving a one-to-many Project -> Task relationship.
    """

    def __init__(
        self,
        entity_id: str,
        title: str,
        owner: User,
        *,
        description: str = "",
        status: str = "active",
        due_date: date | str | None = None,
        created_at: datetime | str | None = None,
        updated_at: datetime | str | None = None,
    ) -> None:
        super().__init__(entity_id, created_at=created_at, updated_at=updated_at)
        self._title = validate_required_text(title, "Project title", max_length=100)
        self._description = validate_optional_text(description, "Project description", max_length=1000)
        self._status = validate_choice(status, "Status", PROJECT_STATUSES)
        self._due_date = parse_due_date(due_date)
        self._owner: User | None = owner
        self._tasks: list[Task] = []
        owner._attach_project(self)

    @property
    def title(self) -> str:
        return self._title

    @title.setter
    def title(self, value: str) -> None:
        self._title = validate_required_text(value, "Project title", max_length=100)
        self.touch()

    @property
    def description(self) -> str:
        return self._description

    @description.setter
    def description(self, value: str | None) -> None:
        self._description = validate_optional_text(value, "Project description", max_length=1000)
        self.touch()

    @property
    def owner(self) -> User:
        if self._owner is None:
            raise RuntimeError("This project has been detached from its owner.")
        return self._owner

    @property
    def status(self) -> str:
        return self._status

    @status.setter
    def status(self, value: str) -> None:
        self._status = validate_choice(value, "Status", PROJECT_STATUSES)
        self.touch()

    @property
    def due_date(self) -> date | None:
        return self._due_date

    @due_date.setter
    def due_date(self, value: date | str | None) -> None:
        self._due_date = parse_due_date(value)
        self.touch()

    @property
    def tasks(self) -> tuple[Task, ...]:
        """Tasks belonging to this project, as an immutable snapshot."""

        return tuple(self._tasks)

    @property
    def contributors(self) -> tuple[User, ...]:
        """Unique users assigned to at least one task in this project."""

        users: dict[str, User] = {}
        for task in self._tasks:
            for user in task.assignees:
                users.setdefault(user.id, user)
        return tuple(sorted(users.values(), key=lambda user: user.name.casefold()))

    @property
    def total_tasks(self) -> int:
        return len(self._tasks)

    @property
    def completed_tasks(self) -> int:
        return sum(1 for task in self._tasks if task.is_done)

    @property
    def open_tasks(self) -> int:
        return self.total_tasks - self.completed_tasks

    @property
    def progress_percent(self) -> int:
        """Completion percentage, rounded to the nearest whole number."""

        if not self._tasks:
            return 0
        return round(self.completed_tasks * 100 / self.total_tasks)

    @property
    def is_overdue(self) -> bool:
        return is_overdue(self._due_date, completed=self._status != "active")

    def _attach_task(self, task: Task) -> None:
        if task not in self._tasks:
            self._tasks.append(task)

    def _detach_task(self, task: Task) -> None:
        if task in self._tasks:
            self._tasks.remove(task)

    def detach(self) -> None:
        """Break all relationships before the project is discarded."""

        for task in list(self._tasks):
            task.detach()
        self._tasks.clear()
        if self._owner is not None:
            self._owner._detach_project(self)
            self._owner = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "owner_id": self.owner.id,
            "status": self.status,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            **self._serialize_timestamps(),
        }

    def summary(self) -> str:
        return f"{self.title} ({self.id}, owner: {self._owner.name if self._owner else 'none'})"

    @classmethod
    def from_dict(cls, data: dict[str, Any], owner: User) -> Project:
        if not isinstance(data, dict):
            raise ValidationError("Project record must be a JSON object.")
        missing = [field for field in ("id", "title") if not data.get(field)]
        if missing:
            raise ValidationError(
                f"Project record is missing required field(s): {', '.join(missing)}."
            )
        return cls(
            data["id"],
            data["title"],
            owner,
            description=data.get("description") or "",
            status=data.get("status", "active"),
            due_date=data.get("due_date"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
        )
