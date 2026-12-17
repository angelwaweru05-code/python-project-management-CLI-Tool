"""Tests for ProjectTracker service rules, relationships, and persistence."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from project_tracker.exceptions import (
    AmbiguousError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from project_tracker.models import Admin, User
from project_tracker.repository import ProjectTracker
from project_tracker.storage import JsonStorage


# ----------------------------------------------------------------------
# Users
# ----------------------------------------------------------------------
class TestUserOperations:
    def test_add_user_assigns_sequential_ids_and_roles(self, tracker: ProjectTracker) -> None:
        alex = tracker.add_user("Alex", "Alex@Example.com")
        sam = tracker.add_user("Sam", role="admin")
        assert alex.id == "U-0001"
        assert alex.email == "alex@example.com"
        assert type(alex) is User
        assert sam.id == "U-0002"
        assert type(sam) is Admin
        assert tracker.users == (alex, sam)

    def test_add_user_rejects_duplicate_name_and_email_case_insensitively(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex", "alex@example.com")
        with pytest.raises(ConflictError, match="already exists"):
            tracker.add_user("  alex ")
        with pytest.raises(ConflictError, match="already exists"):
            tracker.add_user("Alexander", "ALEX@example.com")

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"name": "  "}, "cannot be empty"),
            ({"name": "Alex", "email": "bad"}, "not a valid email"),
            ({"name": "Alex", "role": "owner"}, "Invalid role"),
        ],
    )
    def test_add_user_validates_input(
        self, tracker: ProjectTracker, kwargs: dict[str, str], message: str
    ) -> None:
        with pytest.raises(ValidationError, match=message):
            tracker.add_user(**kwargs)
        assert tracker.users == ()

    def test_update_user(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex", "alex@example.com")
        tracker.add_user("Sam", "sam@example.com")
        updated = tracker.update_user("U-0001", name="Alexander", email="NEW@example.com")
        assert updated.name == "Alexander"
        assert updated.email == "new@example.com"
        assert tracker.get_user("alexander") is updated

        cleared = tracker.update_user(updated.id, email="")
        assert cleared.email is None
        # Updating a user with their own current name/email is allowed.
        same = tracker.update_user(updated.id, name="Alexander", email="")
        assert same is updated

    def test_update_user_rejects_conflicts_and_empty_identifier(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex", "alex@example.com")
        tracker.add_user("Sam", "sam@example.com")
        with pytest.raises(ConflictError, match="already exists"):
            tracker.update_user("Alex", name="sam")
        with pytest.raises(ConflictError, match="already exists"):
            tracker.update_user("Alex", email="SAM@example.com")
        with pytest.raises(ValidationError, match="cannot be empty"):
            tracker.update_user("   ")
        with pytest.raises(NotFoundError):
            tracker.update_user("Nobody", name="X")

    def test_update_user_without_changes_is_a_noop(self, tracker: ProjectTracker) -> None:
        alex = tracker.add_user("Alex")
        before = alex.updated_at
        assert tracker.update_user(alex.id) is alex
        assert alex.updated_at == before

    def test_delete_user_with_projects_requires_cascade(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        tracker.add_project("Alex", "CLI Tool")
        with pytest.raises(ConflictError, match="--cascade"):
            tracker.delete_user("Alex")
        assert tracker.get_user("Alex").projects[0].title == "CLI Tool"

    def test_delete_user_cascade_removes_projects_tasks_and_assignments(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex")
        tracker.add_user("Sam")
        tracker.add_project("Alex", "CLI Tool")
        tracker.add_project("Sam", "Website")
        alex_task = tracker.add_task("CLI Tool", "Alex task", assignees=["Alex", "Sam"])
        other_task = tracker.add_task("Website", "Shared task", assignees=["Alex", "Sam"])

        deleted = tracker.delete_user("Alex", cascade=True)

        assert deleted.name == "Alex"
        assert tracker.get_user("Sam").projects[0].title == "Website"
        assert tracker.get_project("Website") is not None
        assert tracker.get_task(other_task.id) is not None
        assert [user.name for user in tracker.get_task(other_task.id).assignees] == ["Sam"]
        with pytest.raises(NotFoundError):
            tracker.get_project("CLI Tool")
        with pytest.raises(NotFoundError):
            tracker.get_task(alex_task.id)
        assert all(project.title != "CLI Tool" for project in tracker.projects)

    def test_delete_user_without_projects_unassigns_from_other_tasks(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex")
        tracker.add_user("Sam")
        tracker.add_project("Alex", "CLI Tool")
        task = tracker.add_task("CLI Tool", "Task", assignees=["Alex", "Sam"])
        tracker.delete_user("Sam")
        assert [user.name for user in task.assignees] == ["Alex"]

    def test_deleted_ids_are_not_reused(self, tracker: ProjectTracker) -> None:
        first = tracker.add_user("Alex")
        tracker.delete_user(first.id)
        second = tracker.add_user("Sam")
        assert second.id == "U-0002"

    def test_list_and_show_users_sorted_by_name(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Zoe")
        tracker.add_user("Alex")
        tracker.add_user("Maya")
        assert [user.name for user in tracker.list_users()] == ["Alex", "Maya", "Zoe"]

    def test_get_user_matches_id_name_email_and_partial(
        self, tracker: ProjectTracker
    ) -> None:
        alex = tracker.add_user("Alex Waweru", "alex@example.com")
        tracker.add_user("Alexandra", "ally@example.com")
        assert tracker.get_user("U-0001") is alex
        assert tracker.get_user("u-0001") is alex
        assert tracker.get_user("alex waweru") is alex
        assert tracker.get_user("ALEX@EXAMPLE.COM") is alex
        assert tracker.get_user("waweru") is alex
        with pytest.raises(AmbiguousError, match="ambiguous"):
            tracker.get_user("alex")
        with pytest.raises(NotFoundError, match="was not found"):
            tracker.get_user("Nobody")
        with pytest.raises(ValidationError):
            tracker.get_user("")


# ----------------------------------------------------------------------
# Projects
# ----------------------------------------------------------------------
class TestProjectOperations:
    def test_add_project_links_owner(self, tracker: ProjectTracker) -> None:
        alex = tracker.add_user("Alex")
        project = tracker.add_project(
            "Alex",
            "  CLI   Tool ",
            description="  Build a CLI  ",
            due_date="2027-01-31",
        )
        assert project.id == "P-0001"
        assert project.title == "CLI Tool"
        assert project.description == "Build a CLI"
        assert project.due_date == date(2027, 1, 31)
        assert project.owner is alex
        assert alex.projects == (project,)

    def test_duplicate_title_allowed_for_different_owners_only(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex")
        tracker.add_user("Sam")
        first = tracker.add_project("Alex", "CLI Tool")
        with pytest.raises(ConflictError, match="already has a project"):
            tracker.add_project("Alex", "cli tool")
        second = tracker.add_project("Sam", "CLI Tool")
        assert tracker.get_project("CLI Tool", user="Alex") is first
        assert tracker.get_project("CLI Tool", user="Sam") is second
        with pytest.raises(AmbiguousError, match="CLI Tool"):
            tracker.get_project("CLI Tool")

    def test_add_project_validates_input(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        with pytest.raises(ValidationError):
            tracker.add_project("Alex", "   ")
        with pytest.raises(ValidationError, match="Invalid due date"):
            tracker.add_project("Alex", "Title", due_date="soon-ish")
        with pytest.raises(NotFoundError):
            tracker.add_project("Nobody", "Title")
        assert tracker.projects == ()

    def test_update_project(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        project = tracker.add_project("Alex", "CLI Tool", due_date="2027-01-31")
        updated = tracker.update_project(
            project.id,
            title="CLI Toolkit",
            description="New description",
            status="completed",
            due_date="2027-02-28",
        )
        assert updated.title == "CLI Toolkit"
        assert updated.description == "New description"
        assert updated.status == "completed"
        assert updated.due_date == date(2027, 2, 28)

        cleared = tracker.update_project("cli toolkit", due_date=None)
        assert cleared.due_date is None
        before = updated.updated_at
        assert tracker.update_project(updated.id) is updated
        assert updated.updated_at == before

    def test_update_project_rejects_duplicate_title_and_bad_values(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex")
        tracker.add_project("Alex", "One")
        tracker.add_project("Alex", "Two")
        with pytest.raises(ConflictError, match="already has a project"):
            tracker.update_project("Two", title="ONE")
        with pytest.raises(ValidationError):
            tracker.update_project("One", title=" ")
        with pytest.raises(ValidationError, match="Invalid status"):
            tracker.update_project("One", status="paused")
        with pytest.raises(NotFoundError):
            tracker.update_project("Missing", title="X")

    def test_delete_project_requires_force_when_tasks_exist(
        self, tracker: ProjectTracker
    ) -> None:
        alex = tracker.add_user("Alex")
        project = tracker.add_project("Alex", "CLI Tool")
        task = tracker.add_task("CLI Tool", "Task")

        with pytest.raises(ConflictError, match="--force"):
            tracker.delete_project(project.id)
        assert tracker.get_project(project.id) is project

        deleted = tracker.delete_project(project.id, force=True)
        assert deleted.title == "CLI Tool"
        assert tracker.projects == ()
        assert tracker.tasks == ()
        assert alex.projects == ()
        with pytest.raises(NotFoundError):
            tracker.get_task(task.id)

    def test_delete_empty_project_and_no_id_reuse(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        first = tracker.add_project("Alex", "First")
        tracker.delete_project(first.id)
        second = tracker.add_project("Alex", "Second")
        assert second.id == "P-0002"

    def test_list_projects_filters_and_search(self, sample_tracker: ProjectTracker) -> None:
        all_projects = sample_tracker.list_projects()
        assert [project.title for project in all_projects] == ["CLI Tool", "Website"]

        assert [p.title for p in sample_tracker.list_projects(user="alex@example.com")] == [
            "CLI Tool",
            "Website",
        ]
        assert sample_tracker.list_projects(user="Sam") == []

        sample_tracker.update_project("Website", status="completed")
        assert [p.title for p in sample_tracker.list_projects(status="completed")] == ["Website"]
        assert [p.title for p in sample_tracker.list_projects(status="active")] == ["CLI Tool"]

        # Search covers title, description, owner, task titles, and assignees.
        assert [p.title for p in sample_tracker.list_projects(search="marketing")] == ["Website"]
        assert [p.title for p in sample_tracker.list_projects(search="argparse")] == ["CLI Tool"]
        assert [p.title for p in sample_tracker.list_projects(search="alex release")] == ["CLI Tool"]
        assert [p.title for p in sample_tracker.list_projects(search="landing")] == ["Website"]
        assert [p.title for p in sample_tracker.list_projects(search="alex")] == [
            "CLI Tool",
            "Website",
        ]
        assert sample_tracker.list_projects(search="does-not-exist") == []
        assert len(sample_tracker.list_projects(search="   ")) == 2
        assert sample_tracker.list_projects(search="release", status="completed") == []

    def test_list_projects_invalid_filters(self, sample_tracker: ProjectTracker) -> None:
        with pytest.raises(ValidationError):
            sample_tracker.list_projects(status="paused")
        with pytest.raises(ValidationError, match="must be text"):
            sample_tracker.list_projects(search=123)  # type: ignore[arg-type]
        with pytest.raises(NotFoundError):
            sample_tracker.list_projects(user="Nobody")

    def test_search_projects(self, sample_tracker: ProjectTracker) -> None:
        results = sample_tracker.search_projects("CLI", user="Alex")
        assert [project.title for project in results] == ["CLI Tool"]
        assert sample_tracker.search_projects("CLI", user="Sam") == []
        with pytest.raises(ValidationError, match="cannot be empty"):
            sample_tracker.search_projects("   ")

    def test_project_resolution_partial_and_not_found(self, sample_tracker: ProjectTracker) -> None:
        assert sample_tracker.get_project("cli").title == "CLI Tool"
        assert sample_tracker.get_project("p-0002").title == "Website"
        with pytest.raises(NotFoundError, match="--user"):
            sample_tracker.get_project("Mobile App")
        with pytest.raises(ValidationError):
            sample_tracker.get_project("")


# ----------------------------------------------------------------------
# Tasks and many-to-many assignments
# ----------------------------------------------------------------------
class TestTaskOperations:
    def test_add_task_with_assignees(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        tracker.add_user("Sam")
        project = tracker.add_project("Alex", "CLI Tool")
        task = tracker.add_task(
            "CLI Tool",
            "Implement add-task",
            description="Wire the command",
            priority="high",
            due_date="2027-01-31",
            assignees=["Alex", "Sam"],
        )
        assert task.id == "T-0001"
        assert task.project is project
        assert project.tasks == (task,)
        assert task.priority == "high"
        assert task.due_date == date(2027, 1, 31)
        assert [user.name for user in task.assignees] == ["Alex", "Sam"]
        assert [user.name for user in project.contributors] == ["Alex", "Sam"]
        assert [user.name for user in tracker.get_user("Alex").projects[0].contributors] == [
            "Alex",
            "Sam",
        ]

    def test_same_task_title_allowed_in_different_projects(
        self, tracker: ProjectTracker
    ) -> None:
        tracker.add_user("Alex")
        tracker.add_project("Alex", "One")
        tracker.add_project("Alex", "Two")
        first = tracker.add_task("One", "Setup")
        second = tracker.add_task("Two", "Setup")
        assert tracker.get_task("Setup", project="One") is first
        assert tracker.get_task("Setup", project="Two") is second
        with pytest.raises(AmbiguousError, match="Setup"):
            tracker.get_task("Setup")
        with pytest.raises(ConflictError, match="already has a task"):
            tracker.add_task("One", "setup")

    def test_add_task_validation(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        tracker.add_project("Alex", "CLI Tool")
        with pytest.raises(ValidationError, match="cannot be empty"):
            tracker.add_task("CLI Tool", " ")
        with pytest.raises(ValidationError, match="Invalid priority"):
            tracker.add_task("CLI Tool", "Task", priority="urgent")
        with pytest.raises(ValidationError, match="Invalid due date"):
            tracker.add_task("CLI Tool", "Task", due_date="later")
        with pytest.raises(ValidationError, match="more than once"):
            tracker.add_task("CLI Tool", "Task", assignees=["Alex", "alex"])
        with pytest.raises(NotFoundError):
            tracker.add_task("CLI Tool", "Task", assignees=["Nobody"])
        with pytest.raises(NotFoundError):
            tracker.add_task("Missing", "Task")
        assert tracker.tasks == ()

    def test_assign_and_unassign_user(self, sample_tracker: ProjectTracker) -> None:
        task = sample_tracker.assign_user("Write README", "Sam")
        assert [user.name for user in task.assignees] == ["Sam"]
        assert "Sam" in [user.name for user in sample_tracker.get_project("CLI Tool").contributors]

        with pytest.raises(ConflictError, match="already assigned"):
            sample_tracker.assign_user(task.id, "Sam")

        sample_tracker.unassign_user(task.id, "Sam")
        assert task.assignees == ()
        with pytest.raises(NotFoundError, match="not assigned"):
            sample_tracker.unassign_user(task.id, "Sam")
        with pytest.raises(NotFoundError):
            sample_tracker.assign_user(task.id, "Nobody")

    def test_assign_user_many_to_many_across_projects(self, sample_tracker: ProjectTracker) -> None:
        sample_tracker.assign_user("Design landing page", "Alex")
        sam = sample_tracker.get_user("Sam")
        alex = sample_tracker.get_user("Alex")
        sam_tasks = sample_tracker.list_tasks(assignee="Sam")
        alex_tasks = sample_tracker.list_tasks(assignee="Alex")
        assert {task.title for task in sam_tasks} == {"Implement add-task", "Design landing page"}
        assert {task.title for task in alex_tasks} == {
            "Implement add-task",
            "Publish release",
            "Design landing page",
        }
        assert len(alex_tasks) != len(alex.projects)  # tasks span more than one project
        assert "Alex" in [u.name for u in sample_tracker.get_project("Website").contributors]
        assert sam in sample_tracker.get_task("Design landing page").assignees

    def test_update_task_all_fields(self, sample_tracker: ProjectTracker) -> None:
        updated = sample_tracker.update_task(
            "Write README",
            title="Write great README",
            description="Include quick start",
            priority="critical",
            due_date="2027-02-01",
            status="done",
        )
        assert updated.title == "Write great README"
        assert updated.description == "Include quick start"
        assert updated.priority == "critical"
        assert updated.due_date == date(2027, 2, 1)
        assert updated.status == "done"
        assert updated.completed_at is not None

        reopened = sample_tracker.update_task(updated.id, status="todo", due_date=None)
        assert reopened.status == "todo"
        assert reopened.completed_at is None
        assert reopened.due_date is None

        before = reopened.updated_at
        assert sample_tracker.update_task(reopened.id) is reopened
        assert reopened.updated_at == before

    def test_update_task_rejects_duplicates_and_bad_values(
        self, sample_tracker: ProjectTracker
    ) -> None:
        with pytest.raises(ConflictError, match="already has a task"):
            sample_tracker.update_task("Write README", title="publish release")
        with pytest.raises(ConflictError):
            sample_tracker.update_task("Write README", title="IMPLEMENT ADD-TASK")
        # Changing only the letter case of a task's own title is allowed.
        renamed = sample_tracker.update_task("Write README", title="Write Readme")
        assert renamed.title == "Write Readme"
        with pytest.raises(ValidationError, match="Invalid priority"):
            sample_tracker.update_task("Write README", priority="urgent")
        with pytest.raises(ValidationError, match="Invalid task status"):
            sample_tracker.update_task("Write README", status="blocked")
        with pytest.raises(ValidationError):
            sample_tracker.update_task("Write README", title=" ")
        with pytest.raises(NotFoundError):
            sample_tracker.update_task("Missing", title="X")

    def test_complete_and_reopen_task(self, sample_tracker: ProjectTracker) -> None:
        task, changed = sample_tracker.complete_task("Write README")
        assert changed is True
        assert task.is_done is True
        assert task.completed_at is not None

        task, changed = sample_tracker.complete_task("Write README")
        assert changed is False
        assert task.is_done is True

        task, changed = sample_tracker.reopen_task("Write README")
        assert changed is True
        assert task.status == "todo"
        assert task.completed_at is None

        task, changed = sample_tracker.reopen_task("Write README")
        assert changed is False
        assert task.status == "todo"

    def test_delete_task(self, sample_tracker: ProjectTracker) -> None:
        project = sample_tracker.get_project("CLI Tool")
        deleted = sample_tracker.delete_task("Write README")
        assert deleted.title == "Write README"
        assert len(project.tasks) == 2
        assert "Write README" not in [task.title for task in sample_tracker.list_tasks()]
        with pytest.raises(NotFoundError):
            sample_tracker.get_task(deleted.id)
        with pytest.raises(NotFoundError):
            sample_tracker.delete_task("Write README")

    def test_list_tasks_filters(self, sample_tracker: ProjectTracker) -> None:
        titles = lambda tasks: [task.title for task in tasks]  # noqa: E731

        assert titles(sample_tracker.list_tasks()) == [
            "Implement add-task",
            "Write README",
            "Publish release",
            "Design landing page",
        ]
        assert titles(sample_tracker.list_tasks(project="CLI Tool")) == [
            "Implement add-task",
            "Write README",
            "Publish release",
        ]
        assert titles(sample_tracker.list_tasks(project="cli")) == [
            "Implement add-task",
            "Write README",
            "Publish release",
        ]
        assert titles(sample_tracker.list_tasks(assignee="Sam")) == [
            "Implement add-task",
            "Design landing page",
        ]
        assert titles(sample_tracker.list_tasks(assignee="Alex")) == [
            "Implement add-task",
            "Publish release",
        ]
        assert titles(sample_tracker.list_tasks(status="open")) == [
            "Implement add-task",
            "Write README",
            "Design landing page",
        ]
        assert titles(sample_tracker.list_tasks(status="todo")) == [
            "Implement add-task",
            "Write README",
        ]
        assert titles(sample_tracker.list_tasks(status="in_progress")) == ["Design landing page"]
        assert titles(sample_tracker.list_tasks(status="done")) == ["Publish release"]
        assert titles(sample_tracker.list_tasks(priority="high")) == ["Implement add-task"]
        assert titles(sample_tracker.list_tasks(project="CLI Tool", status="open", priority="low")) == [
            "Write README"
        ]
        assert titles(sample_tracker.list_tasks(search="README")) == ["Write README"]
        assert titles(sample_tracker.list_tasks(search="landing")) == ["Design landing page"]
        assert titles(sample_tracker.list_tasks(search="argparse")) == ["Implement add-task"]
        assert titles(sample_tracker.list_tasks(search="sam website")) == ["Design landing page"]
        assert sample_tracker.list_tasks(search="nothing-here") == []
        assert len(sample_tracker.list_tasks(search="  ")) == 4

    def test_list_tasks_invalid_filters(self, sample_tracker: ProjectTracker) -> None:
        with pytest.raises(ValidationError):
            sample_tracker.list_tasks(status="blocked")
        with pytest.raises(ValidationError):
            sample_tracker.list_tasks(priority="urgent")
        with pytest.raises(ValidationError, match="must be text"):
            sample_tracker.list_tasks(search=12)  # type: ignore[arg-type]
        with pytest.raises(NotFoundError):
            sample_tracker.list_tasks(project="Missing")
        with pytest.raises(NotFoundError):
            sample_tracker.list_tasks(assignee="Nobody")

    def test_get_task_scoping_and_partial_matching(
        self, sample_tracker: ProjectTracker
    ) -> None:
        assert sample_tracker.get_task("t-0001").title == "Implement add-task"
        assert sample_tracker.get_task("readme").title == "Write README"
        with pytest.raises(NotFoundError, match="Website"):
            sample_tracker.get_task("Write README", project="Website")
        with pytest.raises(NotFoundError):
            sample_tracker.get_task("Nope", project="CLI Tool")
        with pytest.raises(ValidationError):
            sample_tracker.get_task(" ")

    def test_overdue_task_listing(self, tracker: ProjectTracker) -> None:
        tracker.add_user("Alex")
        tracker.add_project("Alex", "CLI Tool")
        overdue = tracker.add_task(
            "CLI Tool", "Overdue task", due_date=date.today() - timedelta(days=1)
        )
        done = tracker.add_task(
            "CLI Tool", "Done on time", due_date=date.today() - timedelta(days=1)
        )
        tracker.complete_task(done.id)
        tracker.add_task("CLI Tool", "Future task", due_date=date.today() + timedelta(days=1))
        assert [task.title for task in tracker.list_tasks() if task.is_overdue] == [overdue.title]


# ----------------------------------------------------------------------
# Persistence round-trip and dashboard
# ----------------------------------------------------------------------
class TestPersistenceAndDashboard:
    def test_round_trip_preserves_everything(self, data_file, sample_tracker: ProjectTracker) -> None:
        before = sample_tracker.to_dict()
        reloaded = ProjectTracker.load(JsonStorage(data_file))
        assert reloaded.to_dict() == before
        assert reloaded.get_project("CLI Tool").owner.name == "Alex"
        assert [task.title for task in reloaded.get_project("CLI Tool").tasks] == [
            "Implement add-task",
            "Write README",
            "Publish release",
        ]
        assert [user.name for user in reloaded.get_task("Implement add-task").assignees] == [
            "Alex",
            "Sam",
        ]
        assert reloaded.get_task("Publish release").is_done is True

        new_user = reloaded.add_user("Maya")
        assert new_user.id == "U-0003"
        new_project = reloaded.add_project("Maya", "New Project")
        assert new_project.id == "P-0003"
        new_task = reloaded.add_task("New Project", "New Task")
        assert new_task.id == "T-0005"

    def test_load_missing_file_returns_empty_tracker(self, data_file) -> None:
        tracker = ProjectTracker.load(JsonStorage(data_file))
        assert tracker.users == ()
        assert tracker.projects == ()
        assert tracker.tasks == ()
        assert not data_file.exists()

    def test_in_memory_tracker_without_storage(self) -> None:
        tracker = ProjectTracker()
        tracker.add_user("Alex")
        tracker.save()  # no-op without storage
        assert tracker.get_user("Alex").name == "Alex"

    def test_dashboard_stats(self, sample_tracker: ProjectTracker) -> None:
        stats = sample_tracker.dashboard_stats()
        assert stats["users_total"] == 2
        assert stats["admins_total"] == 1
        assert stats["projects_total"] == 2
        assert stats["projects_active"] == 2
        assert stats["projects_completed"] == 0
        assert stats["projects_archived"] == 0
        assert stats["tasks_total"] == 4
        assert stats["tasks_todo"] == 2
        assert stats["tasks_in_progress"] == 1
        assert stats["tasks_done"] == 1
        assert stats["tasks_open"] == 3
        assert stats["tasks_overdue"] == 0
        assert stats["tasks_unassigned"] == 1
        assert stats["completion_rate"] == 25
        assert stats["workload"] == [
            {
                "id": "U-0001",
                "name": "Alex",
                "role": "member",
                "owned_projects": 2,
                "assigned_tasks": 2,
                "completed_tasks": 1,
            },
            {
                "id": "U-0002",
                "name": "Sam",
                "role": "admin",
                "owned_projects": 0,
                "assigned_tasks": 2,
                "completed_tasks": 0,
            },
        ]

    def test_dashboard_on_empty_tracker(self, tracker: ProjectTracker) -> None:
        stats = tracker.dashboard_stats()
        assert stats["users_total"] == 0
        assert stats["projects_total"] == 0
        assert stats["tasks_total"] == 0
        assert stats["completion_rate"] == 0
        assert stats["workload"] == []
