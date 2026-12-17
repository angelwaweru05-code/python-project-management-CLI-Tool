"""Domain model package.

Importing from here keeps application layers decoupled from module layout.
"""

from project_tracker.models.base import Entity
from project_tracker.models.project import PROJECT_STATUSES, Project
from project_tracker.models.task import TASK_PRIORITIES, TASK_STATUSES, Task
from project_tracker.models.user import USER_ROLES, Admin, User

__all__ = [
    "Admin",
    "Entity",
    "PROJECT_STATUSES",
    "Project",
    "TASK_PRIORITIES",
    "TASK_STATUSES",
    "Task",
    "USER_ROLES",
    "User",
]
