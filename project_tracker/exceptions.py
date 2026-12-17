"""Domain-specific exceptions used across the application.

Every expected failure derives from :class:`TrackerError` so the CLI can turn
it into a clean, friendly message (and a non-zero exit code) without showing a
traceback to the user.
"""

from __future__ import annotations


class TrackerError(Exception):
    """Base class for all expected Project Tracker errors."""


class ValidationError(TrackerError):
    """Raised when user input or loaded data fails a validation rule."""


class NotFoundError(TrackerError):
    """Raised when a requested user, project, or task cannot be found."""


class AmbiguousError(TrackerError):
    """Raised when an identifier matches more than one record."""


class ConflictError(TrackerError):
    """Raised when an operation conflicts with existing data or state."""


class StorageError(TrackerError):
    """Raised when the data file cannot be read, parsed, or written."""
