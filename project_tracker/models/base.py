"""Shared base class for persisted domain entities."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from project_tracker.exceptions import ValidationError
from project_tracker.utils import ensure_datetime, serialize_datetime, utc_now


class Entity(ABC):
    """Abstract base for every stored record.

    Encapsulates identity and audit timestamps behind read-only properties.
    Subclasses decide how their own fields are validated and serialized.
    """

    def __init__(
        self,
        entity_id: str,
        *,
        created_at: datetime | str | None = None,
        updated_at: datetime | str | None = None,
    ) -> None:
        if not isinstance(entity_id, str) or not entity_id.strip():
            raise ValidationError("Record ID must be non-empty text.")
        self._id = entity_id.strip()
        now = utc_now()
        self._created_at = ensure_datetime(created_at or now, "Created at")
        self._updated_at = ensure_datetime(updated_at or self._created_at, "Updated at")

    @property
    def id(self) -> str:
        """Stable, human-readable identifier such as ``U-0001``."""

        return self._id

    @property
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def updated_at(self) -> datetime:
        return self._updated_at

    def touch(self) -> None:
        """Record that the entity was modified just now."""

        self._updated_at = utc_now()

    def _serialize_timestamps(self) -> dict[str, str | None]:
        return {
            "created_at": serialize_datetime(self._created_at),
            "updated_at": serialize_datetime(self._updated_at),
        }

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the entity."""

    @abstractmethod
    def summary(self) -> str:
        """Return a short human-readable label used in messages and errors."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self.id!r}, summary={self.summary()!r})"
