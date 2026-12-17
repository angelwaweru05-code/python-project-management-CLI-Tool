"""Reusable validation, date, and formatting helpers."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Iterable, Sequence

from dateutil import parser as date_parser

from project_tracker.exceptions import ValidationError

_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def utc_now() -> datetime:
    """Return the current UTC time, rounded to whole seconds."""

    return datetime.now(timezone.utc).replace(microsecond=0)


def ensure_datetime(value: datetime | str, field: str = "Timestamp") -> datetime:
    """Convert a datetime or ISO-8601 string into a timezone-aware UTC value."""

    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValidationError(f"{field} '{value}' is not a valid ISO-8601 datetime.") from exc
    else:
        raise ValidationError(f"{field} must be a datetime or ISO-8601 string.")

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def serialize_datetime(value: datetime | None) -> str | None:
    """Serialize a datetime as an ISO-8601 UTC string."""

    if value is None:
        return None
    return ensure_datetime(value).isoformat()


def validate_required_text(value: Any, field: str, *, max_length: int = 100) -> str:
    """Validate, trim, and collapse whitespace in a required single-line field."""

    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValidationError(f"{field} cannot be empty.")
    if len(cleaned) > max_length:
        raise ValidationError(f"{field} must be {max_length} characters or fewer.")
    return cleaned


def validate_optional_text(value: Any, field: str, *, max_length: int = 1000) -> str:
    """Validate an optional multi-line text field and return a trimmed string."""

    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise ValidationError(f"{field} must be {max_length} characters or fewer.")
    return cleaned


def validate_email(value: Any) -> str | None:
    """Normalize and validate an optional email address."""

    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("Email must be text.")
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if len(cleaned) > 254 or not _EMAIL_PATTERN.fullmatch(cleaned):
        raise ValidationError(f"'{value}' is not a valid email address.")
    return cleaned


def validate_choice(value: Any, field: str, choices: Sequence[str]) -> str:
    """Validate a value against a fixed set of choices.

    Matching is case-insensitive and accepts hyphens or spaces in place of
    underscores, so ``"In Progress"`` and ``"in-progress"`` both map to
    ``"in_progress"``.
    """

    if not isinstance(value, str):
        raise ValidationError(f"{field} must be one of: {', '.join(choices)}.")
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized not in choices:
        allowed = ", ".join(choices)
        raise ValidationError(f"Invalid {field.lower()} '{value}'. Choose one of: {allowed}.")
    return normalized


def parse_due_date(value: Any, field: str = "due date") -> date | None:
    """Parse an optional due date using python-dateutil.

    ISO dates (``YYYY-MM-DD``) are recommended, but human-friendly values such
    as ``"31 Jan 2027"`` are also accepted. An empty value clears the date.
    """

    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValidationError(f"The {field} must be text such as 2027-01-31.")
    text = value.strip()
    if not text:
        return None
    try:
        return date_parser.parse(text, fuzzy=False).date()
    except (ValueError, OverflowError, TypeError, date_parser.ParserError) as exc:
        raise ValidationError(
            f"Invalid {field} '{value}'. Use YYYY-MM-DD (for example, 2027-01-31)."
        ) from exc


def format_date(value: date | None) -> str:
    """Format a date for tables and detail views."""

    if value is None:
        return "—"
    return f"{value.day} {value.strftime('%b %Y')}"


def format_datetime(value: datetime | None) -> str:
    """Format a timestamp in UTC for display."""

    if value is None:
        return "—"
    utc_value = ensure_datetime(value)
    return f"{utc_value.day} {utc_value.strftime('%b %Y, %H:%M UTC')}"


def is_overdue(due_date: date | None, *, completed: bool = False) -> bool:
    """Return True when a due date is in the past and the item is not done."""

    return bool(due_date is not None and not completed and due_date < date.today())


def unique_by_id(items: Iterable[Any]) -> list[Any]:
    """Return items de-duplicated by their ``id`` attribute, preserving order."""

    seen: set[str] = set()
    result: list[Any] = []
    for item in items:
        if item.id not in seen:
            seen.add(item.id)
            result.append(item)
    return result
