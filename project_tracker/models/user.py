"""User entities and role-based subclasses."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from project_tracker.exceptions import ValidationError
from project_tracker.models.base import Entity
from project_tracker.utils import validate_choice, validate_email, validate_required_text

if TYPE_CHECKING:
    from project_tracker.models.project import Project

USER_ROLES = ("member", "admin")


class User(Entity):
    """A team member who can own projects and contribute to tasks.

    A user has a one-to-many relationship with projects (a user owns many
    projects, and each project has exactly one owner). Tasks reference users
    through their assignee list, forming a many-to-many relationship.
    """

    role = "member"

    def __init__(
        self,
        entity_id: str,
        name: str,
        email: str | None = None,
        *,
        created_at: datetime | str | None = None,
        updated_at: datetime | str | None = None,
    ) -> None:
        super().__init__(entity_id, created_at=created_at, updated_at=updated_at)
        self._name = validate_required_text(name, "User name", max_length=60)
        self._email = validate_email(email)
        self._projects: list[Project] = []

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = validate_required_text(value, "User name", max_length=60)
        self.touch()

    @property
    def email(self) -> str | None:
        return self._email

    @email.setter
    def email(self, value: str | None) -> None:
        self._email = validate_email(value)
        self.touch()

    @property
    def projects(self) -> tuple[Project, ...]:
        """Projects owned by this user, as an immutable snapshot."""

        return tuple(self._projects)

    @property
    def can_manage_users(self) -> bool:
        """Whether the user's role grants administrative privileges."""

        return False

    def _attach_project(self, project: Project) -> None:
        """Register an owned project (called by ``Project`` on creation)."""

        if project not in self._projects:
            self._projects.append(project)

    def _detach_project(self, project: Project) -> None:
        """Remove an owned project when it is deleted."""

        if project in self._projects:
            self._projects.remove(project)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            **self._serialize_timestamps(),
        }

    def summary(self) -> str:
        return f"{self.name} ({self.id})"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> User:
        """Build the appropriate ``User`` subclass from stored JSON data."""

        if not isinstance(data, dict):
            raise ValidationError("User record must be a JSON object.")
        missing = [field for field in ("id", "name") if not data.get(field)]
        if missing:
            raise ValidationError(f"User record is missing required field(s): {', '.join(missing)}.")
        role = validate_choice(data.get("role", "member"), "Role", USER_ROLES)
        user_cls = Admin if role == "admin" else User
        return user_cls(
            data["id"],
            data["name"],
            data.get("email"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
        )


class Admin(User):
    """An administrator who can manage users in addition to owning projects."""

    role = "admin"

    @property
    def can_manage_users(self) -> bool:
        return True
