"""Tests for JSON persistence and data-file validation."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from project_tracker.exceptions import StorageError
from project_tracker.repository import ProjectTracker
from project_tracker.storage import JsonStorage


def valid_data() -> dict[str, Any]:
    """Return a minimal valid data document that individual tests can mutate."""

    return {
        "schema_version": 1,
        "users": [
            {"id": "U-0001", "name": "Alex", "email": "alex@example.com", "role": "member"},
        ],
        "projects": [
            {
                "id": "P-0001",
                "title": "CLI Tool",
                "description": "",
                "owner_id": "U-0001",
                "status": "active",
                "due_date": None,
            }
        ],
        "tasks": [
            {
                "id": "T-0001",
                "project_id": "P-0001",
                "title": "Implement add-task",
                "description": "",
                "status": "todo",
                "priority": "medium",
                "due_date": None,
                "assignee_ids": ["U-0001"],
            }
        ],
    }


class TestJsonStorage:
    def test_load_missing_file_returns_none(self, tmp_path: Path) -> None:
        assert JsonStorage(tmp_path / "missing.json").load() is None

    def test_save_creates_parent_directories_and_pretty_json(self, tmp_path: Path) -> None:
        path = tmp_path / "nested" / "deeper" / "tracker.json"
        storage = JsonStorage(path)
        payload = {"schema_version": 1, "name": "Zoë", "items": [1, 2, 3]}
        storage.save(payload)

        assert path.exists()
        raw = path.read_text(encoding="utf-8")
        assert raw.endswith("\n")
        assert "Zoë" in raw
        assert "\n  " in raw
        assert storage.load() == payload
        assert list(path.parent.glob("*.tmp")) == []

    def test_save_overwrites_existing_file_without_leaving_temp_files(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "tracker.json"
        storage = JsonStorage(path)
        storage.save({"value": 1})
        storage.save({"value": 2})
        assert storage.load() == {"value": 2}
        assert [entry.name for entry in tmp_path.iterdir()] == ["tracker.json"]

    def test_load_accepts_utf8_bom(self, tmp_path: Path) -> None:
        path = tmp_path / "bom.json"
        path.write_text("\ufeff" + json.dumps({"schema_version": 1}), encoding="utf-8")
        assert JsonStorage(path).load() == {"schema_version": 1}

    def test_load_rejects_invalid_json(self, tmp_path: Path) -> None:
        path = tmp_path / "tracker.json"
        path.write_text('{"schema_version": 1, "users": [}', encoding="utf-8")
        with pytest.raises(StorageError, match="not valid JSON") as excinfo:
            JsonStorage(path).load()
        assert "line 1" in str(excinfo.value)

    @pytest.mark.parametrize("content", ["", "   \n\t"])
    def test_load_rejects_empty_file(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "tracker.json"
        path.write_text(content, encoding="utf-8")
        with pytest.raises(StorageError, match="is empty"):
            JsonStorage(path).load()

    def test_load_rejects_non_object_json(self, tmp_path: Path) -> None:
        path = tmp_path / "tracker.json"
        path.write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(StorageError, match="JSON object"):
            JsonStorage(path).load()

    def test_load_reports_unreadable_path(self, tmp_path: Path) -> None:
        directory = tmp_path / "a-directory"
        directory.mkdir()
        with pytest.raises(StorageError, match="Could not read data file"):
            JsonStorage(directory).load()

    def test_save_reports_write_failure_and_cleans_up_temp_file(self, tmp_path: Path) -> None:
        directory = tmp_path / "target-is-directory"
        directory.mkdir()
        storage = JsonStorage(directory)
        with pytest.raises(StorageError, match="Could not save data"):
            storage.save({"schema_version": 1})
        assert [entry.name for entry in tmp_path.iterdir()] == ["target-is-directory"]

    def test_save_reports_serialization_failure(self, tmp_path: Path) -> None:
        storage = JsonStorage(tmp_path / "tracker.json")
        with pytest.raises(StorageError, match="Could not serialize"):
            storage.save({"bad": {1, 2, 3}})
        assert not storage.path.exists()

    def test_path_expands_user(self) -> None:
        storage = JsonStorage("~/project-tracker-test.json")
        assert "~" not in str(storage.path)


class TestLoadingData:
    def test_valid_document_loads_relationships(self, tmp_path: Path) -> None:
        path = tmp_path / "tracker.json"
        path.write_text(json.dumps(valid_data()), encoding="utf-8")
        tracker = ProjectTracker.load(JsonStorage(path))
        user = tracker.get_user("U-0001")
        project = tracker.get_project("P-0001")
        task = tracker.get_task("T-0001")
        assert project.owner is user
        assert user.projects == (project,)
        assert task.project is project
        assert project.tasks == (task,)
        assert task.assignees == (user,)
        assert project.contributors == (user,)

    def _write_and_expect(self, tmp_path: Path, data: dict[str, Any], message: str) -> None:
        path = tmp_path / "tracker.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(StorageError, match=message):
            ProjectTracker.load(JsonStorage(path))

    def test_missing_schema_version(self, tmp_path: Path) -> None:
        data = valid_data()
        del data["schema_version"]
        self._write_and_expect(tmp_path, data, "missing 'schema_version'")

    def test_unsupported_schema_version(self, tmp_path: Path) -> None:
        data = valid_data()
        data["schema_version"] = 99
        self._write_and_expect(tmp_path, data, "Unsupported data schema version 99")

    @pytest.mark.parametrize("section", ["users", "projects", "tasks"])
    def test_missing_or_invalid_section(self, tmp_path: Path, section: str) -> None:
        data = valid_data()
        del data[section]
        self._write_and_expect(tmp_path, data, f"must contain a '{section}' list")
        data = valid_data()
        data[section] = {"not": "a list"}
        self._write_and_expect(tmp_path, data, f"must contain a '{section}' list")

    def test_non_object_records(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"] = ["oops"]
        self._write_and_expect(tmp_path, data, "Invalid user record")
        data = valid_data()
        data["projects"] = ["oops"]
        self._write_and_expect(tmp_path, data, "Invalid project record")
        data = valid_data()
        data["tasks"] = ["oops"]
        self._write_and_expect(tmp_path, data, "Invalid task record")

    def test_invalid_user_record(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"][0]["email"] = "not-an-email"
        self._write_and_expect(tmp_path, data, "Invalid user record")

    def test_duplicate_user_id(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"].append(
            {"id": "U-0001", "name": "Sam", "email": "sam@example.com", "role": "member"}
        )
        self._write_and_expect(tmp_path, data, "Duplicate user ID 'U-0001'")

    def test_duplicate_user_name(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"].append({"id": "U-0002", "name": " alex ", "email": None, "role": "member"})
        self._write_and_expect(tmp_path, data, "Duplicate user name 'alex'")

    def test_duplicate_user_email(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"].append(
            {"id": "U-0002", "name": "Sam", "email": "ALEX@example.com", "role": "member"}
        )
        self._write_and_expect(tmp_path, data, "Duplicate user email 'alex@example.com'")

    def test_project_unknown_owner(self, tmp_path: Path) -> None:
        data = valid_data()
        data["projects"][0]["owner_id"] = "U-9999"
        self._write_and_expect(tmp_path, data, "references unknown owner 'U-9999'")
        data = valid_data()
        del data["projects"][0]["owner_id"]
        self._write_and_expect(tmp_path, data, "references unknown owner 'None'")

    def test_invalid_project_record(self, tmp_path: Path) -> None:
        data = valid_data()
        data["projects"][0]["status"] = "paused"
        self._write_and_expect(tmp_path, data, "Invalid project record 'P-0001'")

    def test_duplicate_project_id(self, tmp_path: Path) -> None:
        data = valid_data()
        data["projects"].append(
            {"id": "P-0001", "title": "Other", "owner_id": "U-0001", "status": "active"}
        )
        self._write_and_expect(tmp_path, data, "Duplicate project ID 'P-0001'")

    def test_duplicate_project_title_for_owner(self, tmp_path: Path) -> None:
        data = valid_data()
        data["projects"].append(
            {"id": "P-0002", "title": "cli tool", "owner_id": "U-0001", "status": "active"}
        )
        self._write_and_expect(tmp_path, data, "duplicate project title 'cli tool'")

    def test_task_unknown_project(self, tmp_path: Path) -> None:
        data = valid_data()
        data["tasks"][0]["project_id"] = "P-9999"
        self._write_and_expect(tmp_path, data, "references unknown project 'P-9999'")

    def test_invalid_task_record(self, tmp_path: Path) -> None:
        data = valid_data()
        data["tasks"][0]["priority"] = "urgent"
        self._write_and_expect(tmp_path, data, "Invalid task record 'T-0001'")

    def test_task_unknown_assignee(self, tmp_path: Path) -> None:
        data = valid_data()
        data["tasks"][0]["assignee_ids"] = ["U-9999"]
        self._write_and_expect(tmp_path, data, "unknown assignee 'U-9999'")

    def test_duplicate_task_id(self, tmp_path: Path) -> None:
        data = valid_data()
        data["tasks"].append(
            {
                "id": "T-0001",
                "project_id": "P-0001",
                "title": "Other task",
                "assignee_ids": [],
            }
        )
        self._write_and_expect(tmp_path, data, "Duplicate task ID 'T-0001'")

    def test_duplicate_task_title_in_project(self, tmp_path: Path) -> None:
        data = valid_data()
        data["tasks"].append(
            {
                "id": "T-0002",
                "project_id": "P-0001",
                "title": "implement ADD-TASK",
                "assignee_ids": [],
            }
        )
        self._write_and_expect(tmp_path, data, "duplicate task title 'implement ADD-TASK'")

    def test_failed_hydration_reports_invalid_timestamp(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"][0]["created_at"] = "yesterday"
        self._write_and_expect(tmp_path, data, "Invalid user record")

    def test_non_sequential_ids_do_not_break_sequence_generation(self, tmp_path: Path) -> None:
        data = valid_data()
        data["users"][0]["id"] = "U-LEAD"
        data["projects"][0]["owner_id"] = "U-LEAD"
        data["tasks"][0]["assignee_ids"] = ["U-LEAD"]
        path = tmp_path / "tracker.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        tracker = ProjectTracker.load(JsonStorage(path))
        assert tracker.add_user("Sam").id == "U-0001"

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda d: d["users"].append(copy.deepcopy(d["users"][0])),
            lambda d: d["tasks"][0].update({"project_id": None}),
        ],
    )
    def test_more_malformed_documents(
        self, tmp_path: Path, mutate: Callable[[dict[str, Any]], object]
    ) -> None:
        data = valid_data()
        mutate(data)
        path = tmp_path / "tracker.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(StorageError):
            ProjectTracker.load(JsonStorage(path))
