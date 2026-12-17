"""Tests for reusable validation and formatting utilities."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from project_tracker.exceptions import ValidationError
from project_tracker.utils import (
    ensure_datetime,
    format_date,
    format_datetime,
    is_overdue,
    parse_due_date,
    serialize_datetime,
    unique_by_id,
    utc_now,
    validate_choice,
    validate_email,
    validate_optional_text,
    validate_required_text,
)


class TestRequiredText:
    def test_trims_and_collapses_whitespace(self) -> None:
        assert validate_required_text("  Alex   Waweru \n", "Name") == "Alex Waweru"

    @pytest.mark.parametrize("value", ["", "   ", "\n\t"])
    def test_rejects_blank_values(self, value: str) -> None:
        with pytest.raises(ValidationError, match="cannot be empty"):
            validate_required_text(value, "Name")

    def test_rejects_non_text(self) -> None:
        with pytest.raises(ValidationError, match="must be text"):
            validate_required_text(123, "Name")

    def test_rejects_overlong_text(self) -> None:
        with pytest.raises(ValidationError, match="5 characters or fewer"):
            validate_required_text("abcdef", "Name", max_length=5)


class TestOptionalText:
    def test_none_becomes_empty_string(self) -> None:
        assert validate_optional_text(None, "Description") == ""

    def test_keeps_internal_newlines_but_trims_edges(self) -> None:
        assert validate_optional_text("  line one\nline two  ", "Description") == "line one\nline two"

    def test_rejects_overlong_text_and_non_text(self) -> None:
        with pytest.raises(ValidationError):
            validate_optional_text("abcdef", "Description", max_length=5)
        with pytest.raises(ValidationError, match="must be text"):
            validate_optional_text(42, "Description")


class TestEmail:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, None),
            ("", None),
            ("   ", None),
            ("  Alex@Example.COM ", "alex@example.com"),
            ("first.last+tag@sub.example.co.uk", "first.last+tag@sub.example.co.uk"),
        ],
    )
    def test_normalizes_and_accepts_valid_emails(self, raw: str | None, expected: str | None) -> None:
        assert validate_email(raw) == expected

    @pytest.mark.parametrize("raw", ["alex", "alex@", "@example.com", "alex@example", "a b@example.com"])
    def test_rejects_invalid_emails(self, raw: str) -> None:
        with pytest.raises(ValidationError, match="not a valid email"):
            validate_email(raw)

    def test_rejects_non_text(self) -> None:
        with pytest.raises(ValidationError, match="must be text"):
            validate_email(123)


class TestChoice:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("high", "high"),
            (" HIGH ", "high"),
            ("in-progress", "in_progress"),
            ("In Progress", "in_progress"),
        ],
    )
    def test_normalizes_choices(self, value: str, expected: str) -> None:
        assert validate_choice(value, "Status", ("high", "in_progress")) == expected

    def test_invalid_choice_lists_allowed_values(self) -> None:
        with pytest.raises(ValidationError, match="low, medium, high"):
            validate_choice("urgent", "Priority", ("low", "medium", "high"))

    def test_non_text_choice(self) -> None:
        with pytest.raises(ValidationError):
            validate_choice(None, "Priority", ("low",))


class TestDates:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, None),
            ("", None),
            ("   ", None),
            ("2027-01-31", date(2027, 1, 31)),
            ("31 Jan 2027", date(2027, 1, 31)),
            ("Jan 31, 2027", date(2027, 1, 31)),
            (date(2027, 1, 31), date(2027, 1, 31)),
            (datetime(2027, 1, 31, 12, 30, tzinfo=timezone.utc), date(2027, 1, 31)),
        ],
    )
    def test_parses_supported_values(self, raw: object, expected: date | None) -> None:
        assert parse_due_date(raw) == expected

    @pytest.mark.parametrize("raw", ["not-a-date", "2027-02-30", "31/31/2027", "tomorrow-ish"])
    def test_rejects_invalid_dates(self, raw: str) -> None:
        with pytest.raises(ValidationError, match="Invalid due date"):
            parse_due_date(raw)

    def test_rejects_non_text_values(self) -> None:
        with pytest.raises(ValidationError, match="must be text"):
            parse_due_date(20270131)

    def test_custom_field_name_in_error(self) -> None:
        with pytest.raises(ValidationError, match="Invalid start date"):
            parse_due_date("nope", field="start date")

    def test_format_date(self) -> None:
        assert format_date(None) == "—"
        assert format_date(date(2027, 1, 5)) == "5 Jan 2027"

    def test_datetime_helpers(self) -> None:
        naive = ensure_datetime(datetime(2027, 1, 5, 8, 30))
        assert naive.tzinfo == timezone.utc
        from_z = ensure_datetime("2027-01-05T10:30:00Z")
        assert from_z == datetime(2027, 1, 5, 10, 30, tzinfo=timezone.utc)
        assert serialize_datetime(None) is None
        assert serialize_datetime(naive) == "2027-01-05T08:30:00+00:00"
        assert format_datetime(None) == "—"
        assert format_datetime(naive) == "5 Jan 2027, 08:30 UTC"

    @pytest.mark.parametrize("value", ["not-a-timestamp", "", 123, None])
    def test_ensure_datetime_rejects_invalid_values(self, value: object) -> None:
        with pytest.raises(ValidationError):
            ensure_datetime(value, "Created at")  # type: ignore[arg-type]

    def test_utc_now_is_whole_second_utc(self) -> None:
        now = utc_now()
        assert now.tzinfo == timezone.utc
        assert now.microsecond == 0


class TestOverdue:
    def test_past_due_date_is_overdue_only_when_not_completed(self) -> None:
        yesterday = date.today() - timedelta(days=1)
        assert is_overdue(yesterday) is True
        assert is_overdue(yesterday, completed=True) is False
        assert is_overdue(date.today()) is False
        assert is_overdue(date.today() + timedelta(days=1)) is False
        assert is_overdue(None) is False


def test_unique_by_id_preserves_order() -> None:
    class Item:
        def __init__(self, item_id: str) -> None:
            self.id = item_id

    a, b, c = Item("a"), Item("b"), Item("c")
    assert unique_by_id([a, b, a, c, b]) == [a, b, c]
