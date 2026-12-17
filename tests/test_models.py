"""Unit tests for the object-oriented domain model."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from project_tracker.exceptions import ConflictError, NotFoundError, ValidationError
from project_tracker.models import Admin, Entity, Project, Task, User


# ----------------------------------------------------------------------
# Users
# ----------------------------------------------------------------------
class TestUser:
    def test_creates_user_with_normalized_fields(self) -> None:
        user = User("U-0001", "  Alex   Waweru ", " Alex@Example.COM ")
        assert user.id == "U-0001"
        assert user.name == "Alex Waweru"
        assert user.email == "alex@example.com"
        assert user.role == "member"
        assert user.can_manage_users is False
        assert user.projects == ()

    def test_user_without_email(self) -> None:
        user = User("U-0001", "Alex")
        assert user.email is None
        assert user.to_dict()["email"] is None

    def test_projects_and_collections_are_encapsulated(self) -> None:
        user = User("U-0001", "Alex")
        with pytest.raises(AttributeError):
            user.projects = ()  # type: ignore[misc]
        with pytest.raises(AttributeError):
            user.id = "U-9999"  # type: ignore[misc]

    def test_setters_validate_and_touch_timestamp(self) -> None:
        old = datetime(2020, 1, 1, tzinfo=timezone.utc)
        user = User("U-0001", "Alex", created_at=old, updated_at=old)
        user.name = "  Alexander  "
        assert user.name == "Alexander"
        assert user.updated_at > old
        user.email = "NEW@Example.com"
        assert user.email == "new@example.com"
        user.email = "   "
        assert user.email is None
        with pytest.raises(ValidationError):
            user.name = "   "
        with pytest.raises(ValidationError):
            user.email = "bad-email"

    def test_admin_is_a_user_subclass_with_extra_capability(self) -> None:
        admin = Admin("U-0002", "Sam")
        assert isinstance(admin, User)
        assert isinstance(admin, Entity)
        assert admin.role == "admin"
        assert admin.can_manage_users is True
        assert admin.to_dict()["role"] == "admin"

    def test_from_dict_builds_correct_subclass(self) -> None:
        member = User.from_dict({"id": "U-0001", "name": "Alex"})
        admin = User.from_dict({"id": "U-0002", "name": "Sam", "role": "admin"})
        assert type(member) is User
        assert type(admin) is Admin

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ("not-a-dict", "JSON object"),
            ({"name": "Alex"}, "missing required field"),
            ({"id": "U-0001"}, "missing required field"),
            ({"id": "U-0001", "name": "Alex", "role": "owner"}, "Invalid role"),
        ],
    )
    def test_from_dict_rejects_bad_records(self, payload: object, message: str) -> None:
        with pytest.raises(ValidationError, match=message):
            User.from_dict(payload)  # type: ignore[arg-type]

    def test_summary(self) -> None:
        assert User("U-0001", "Alex").summary() == "Alex (U-0001)"

    def test_entity_is_abstract(self) -> None:
        with pytest.raises(TypeError):
            Entity("X-0001")  # type: ignore[abstract]


# ----------------------------------------------------------------------
# Projects
# ----------------------------------------------------------------------
class TestProject:
    def test_creating_project_links_it_to_owner(self) -> None:
        owner = User("U-0001", "Alex")
        project = Project("P-0001", "CLI Tool", owner)
        assert project.owner is owner
        assert owner.projects == (project,)
        assert project.tasks == ()
        assert project.status == "active"
        assert project.description == ""

    def test_invalid_project_inputs_do_not_attach(self) -> None:
        owner = User("U-0001", "Alex")
        with pytest.raises(ValidationError):
            Project("P-0001", "   ", owner)
        with pytest.raises(ValidationError):
            Project("P-0001", "CLI Tool", owner, status="paused")
        with pytest.raises(ValidationError):
            Project("P-0001", "CLI Tool", owner, due_date="not-a-date")
        assert owner.projects == ()

    def test_setters(self) -> None:
        old = datetime(2020, 1, 1, tzinfo=timezone.utc)
        owner = User("U-0001", "Alex")
        project = Project("P-0001", "CLI Tool", owner, created_at=old, updated_at=old)
        project.title = "New Title"
        project.description = "  Details  "
        project.status = "Completed"
        project.due_date = "2027-03-31"
        assert project.title == "New Title"
        assert project.description == "Details"
        assert project.status == "completed"
        assert project.due_date == date(2027, 3, 31)
        assert project.updated_at > old
        project.due_date = None
        assert project.due_date is None

    def test_tasks_progress_and_contributors(self) -> None:
        owner = User("U-0001", "Alex")
        sam = User("U-0002", "Sam")
        project = Project("P-0001", "CLI Tool", owner)
        first = Task("T-0001", "First", project, assignees=[owner])
        second = Task("T-0002", "Second", project, assignees=[sam, owner])
        third = Task("T-0003", "Third", project)

        assert project.tasks == (first, second, third)
        assert first.project is project
        assert project.total_tasks == 3
        assert project.completed_tasks == 0
        assert project.open_tasks == 3
        assert project.progress_percent == 0
        assert project.contributors == (owner, sam)

        first.mark_complete()
        assert project.completed_tasks == 1
        assert project.open_tasks == 2
        assert project.progress_percent == 33
        second.mark_complete()
        assert project.progress_percent == 67

    def test_empty_project_progress_is_zero(self) -> None:
        project = Project("P-0001", "Empty", User("U-0001", "Alex"))
        assert project.progress_percent == 0
        assert project.contributors == ()

    def test_overdue_uses_status(self) -> None:
        project = Project("P-0001", "Late", User("U-0001", "Alex"), due_date=date.today() - timedelta(days=1))
        assert project.is_overdue is True
        project.due_date = date.today() + timedelta(days=1)
        assert project.is_overdue is False
        project.due_date = date.today() - timedelta(days=1)
        project.status = "completed"
        assert project.is_overdue is False

    def test_detach_removes_relationships(self) -> None:
        owner = User("U-0001", "Alex")
        project = Project("P-0001", "CLI Tool", owner)
        task = Task("T-0001", "First", project, assignees=[owner])
        project.detach()
        assert owner.projects == ()
        assert project.tasks == ()
        assert task.assignees == ()
        with pytest.raises(RuntimeError):
            _ = project.owner
        with pytest.raises(RuntimeError):
            _ = task.project
        with pytest.raises(RuntimeError):
            project.to_dict()

    def test_to_dict_and_from_dict(self) -> None:
        owner = User("U-0001", "Alex")
        project = Project(
            "P-0001",
            "CLI Tool",
            owner,
            description="Build it",
            status="active",
            due_date="2027-01-31",
        )
        data = project.to_dict()
        assert data["owner_id"] == "U-0001"
        assert data["due_date"] == "2027-01-31"
        rebuilt = Project.from_dict(data, owner)
        assert rebuilt.title == project.title
        assert rebuilt.description == "Build it"
        assert rebuilt.due_date == date(2027, 1, 31)
        assert rebuilt.owner is owner
        assert rebuilt.created_at == project.created_at

    def test_from_dict_requires_id_and_title(self) -> None:
        owner = User("U-0001", "Alex")
        with pytest.raises(ValidationError, match="missing required field"):
            Project.from_dict({"title": "No ID"}, owner)
        with pytest.raises(ValidationError, match="JSON object"):
            Project.from_dict(["bad"], owner)  # type: ignore[arg-type]

    def test_summary(self) -> None:
        owner = User("U-0001", "Alex")
        assert Project("P-0001", "CLI Tool", owner).summary() == "CLI Tool (P-0001, owner: Alex)"


# ----------------------------------------------------------------------
# Tasks
# ----------------------------------------------------------------------
class TestTask:
    @pytest.fixture
    def setup(self) -> tuple[User, User, Project]:
        alex = User("U-0001", "Alex")
        sam = User("U-0002", "Sam")
        project = Project("P-0001", "CLI Tool", alex)
        return alex, sam, project

    def test_creating_task_links_to_project(self, setup: tuple[User, User, Project]) -> None:
        alex, _, project = setup
        task = Task("T-0001", "Implement add-task", project, assignees=[alex])
        assert task.project is project
        assert project.tasks == (task,)
        assert task.assignees == (alex,)
        assert task.status == "todo"
        assert task.priority == "medium"
        assert task.completed_at is None
        assert task.is_done is False
        assert task.is_overdue is False

    def test_invalid_inputs_do_not_attach(self, setup: tuple[User, User, Project]) -> None:
        alex, _, project = setup
        with pytest.raises(ValidationError):
            Task("T-0001", " ", project)
        with pytest.raises(ValidationError):
            Task("T-0001", "Task", project, priority="urgent")
        with pytest.raises(ValidationError):
            Task("T-0001", "Task", project, assignees=[alex, alex])
        with pytest.raises(ValidationError):
            Task("T-0001", "Task", project, due_date="not-a-date")
        assert project.tasks == ()

    def test_complete_and_reopen_transitions(self, setup: tuple[User, User, Project]) -> None:
        _, _, project = setup
        task = Task("T-0001", "Task", project)
        assert task.mark_complete() is True
        assert task.is_done is True
        assert task.status == "done"
        assert task.completed_at is not None
        assert task.mark_complete() is False
        assert task.reopen() is True
        assert task.status == "todo"
        assert task.completed_at is None
        assert task.reopen() is False

    def test_status_setter_tracks_completion_time(self, setup: tuple[User, User, Project]) -> None:
        _, _, project = setup
        task = Task("T-0001", "Task", project)
        task.status = "in_progress"
        assert task.completed_at is None
        task.status = "done"
        completed_at = task.completed_at
        assert completed_at is not None
        task.status = "done"
        assert task.completed_at == completed_at
        task.status = "todo"
        assert task.completed_at is None

    def test_assign_and_unassign(self, setup: tuple[User, User, Project]) -> None:
        alex, sam, project = setup
        task = Task("T-0001", "Task", project)
        task.assign(alex)
        assert task.assignees == (alex,)
        with pytest.raises(ConflictError, match="already assigned"):
            task.assign(alex)
        task.assign(sam)
        assert task.assignees == (alex, sam)
        task.unassign(alex)
        assert task.assignees == (sam,)
        with pytest.raises(NotFoundError, match="not assigned"):
            task.unassign(alex)

    def test_overdue_and_setters(self, setup: tuple[User, User, Project]) -> None:
        _, _, project = setup
        old = datetime(2020, 1, 1, tzinfo=timezone.utc)
        task = Task(
            "T-0001",
            "Task",
            project,
            due_date=date.today() - timedelta(days=1),
            created_at=old,
            updated_at=old,
        )
        assert task.is_overdue is True
        task.mark_complete()
        assert task.is_overdue is False

        task.title = "Renamed"
        task.description = " Details "
        task.priority = "Critical"
        task.due_date = "2099-01-01"
        assert task.title == "Renamed"
        assert task.description == "Details"
        assert task.priority == "critical"
        assert task.due_date == date(2099, 1, 1)
        assert task.updated_at > old

    def test_to_dict_and_from_dict(self, setup: tuple[User, User, Project]) -> None:
        alex, sam, project = setup
        task = Task(
            "T-0001",
            "Task",
            project,
            description="Details",
            priority="high",
            due_date="2027-01-31",
            assignees=[alex, sam],
        )
        task.mark_complete()
        data = task.to_dict()
        assert data["project_id"] == "P-0001"
        assert data["assignee_ids"] == ["U-0001", "U-0002"]
        assert data["status"] == "done"
        assert data["completed_at"] is not None

        rebuilt = Task.from_dict(data, project, {"U-0001": alex, "U-0002": sam})
        assert rebuilt.title == "Task"
        assert rebuilt.priority == "high"
        assert rebuilt.assignees == (alex, sam)
        assert rebuilt.is_done is True
        assert rebuilt.completed_at == task.completed_at

    def test_from_dict_done_without_completed_at_uses_updated_at(
        self, setup: tuple[User, User, Project]
    ) -> None:
        _, _, project = setup
        data = {
            "id": "T-0001",
            "title": "Legacy task",
            "status": "done",
            "completed_at": None,
            "updated_at": "2026-01-02T03:04:05+00:00",
        }
        rebuilt = Task.from_dict(data, project, {})
        assert rebuilt.completed_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ("bad", "JSON object"),
            ({"title": "No ID"}, "missing required field"),
            ({"id": "T-0001"}, "missing required field"),
            ({"id": "T-0001", "title": "Task", "assignee_ids": "U-0001"}, "must be a list"),
            ({"id": "T-0001", "title": "Task", "assignee_ids": ["U-9999"]}, "unknown assignee"),
            ({"id": "T-0001", "title": "Task", "assignee_ids": [123]}, "unknown assignee"),
            ({"id": "T-0001", "title": "Task", "status": "blocked"}, "Invalid task status"),
        ],
    )
    def test_from_dict_rejects_bad_records(
        self, setup: tuple[User, User, Project], payload: object, message: str
    ) -> None:
        _, _, project = setup
        with pytest.raises(ValidationError, match=message):
            Task.from_dict(payload, project, {})  # type: ignore[arg-type]

        if isinstance(payload, dict) and payload.get("title"):
            # A failed construction must not leave a dangling task in the project.
            assert project.tasks == ()

    def test_summary(self, setup: tuple[User, User, Project]) -> None:
        _, _, project = setup
        task = Task("T-0001", "Task", project)
        assert task.summary() == "Task (T-0001, project: CLI Tool)"
        task.detach()
        assert task.summary() == "Task (T-0001, project: no project)"
