"""Tests for moving between months with Month.plus (Step 23)."""

import pytest

from pennytrack.budgets import Month
from pennytrack.validation import ValidationError


@pytest.mark.parametrize(
    ("start", "step", "expected"),
    [
        ("2026-12", 1, "2027-01"),
        ("2027-01", -1, "2026-12"),
        ("2026-05", 0, "2026-05"),
        ("2026-05", 12, "2027-05"),
        ("2026-05", -17, "2024-12"),
    ],
)
def test_plus_moves_across_years(start: str, step: int, expected: str) -> None:
    assert str(Month.parse(start).plus(step)) == expected


@pytest.mark.parametrize(("start", "step"), [("9999-12", 1), ("0001-01", -1)])
def test_plus_refuses_months_outside_the_calendar(start: str, step: int) -> None:
    with pytest.raises(ValidationError, match="Not a real month"):
        Month.parse(start).plus(step)
