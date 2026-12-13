from datetime import date, datetime
from decimal import Decimal

import pytest

from pennytrack.validation import (
    MAX_AMOUNT,
    ValidationError,
    ensure_date,
    parse_amount,
    parse_date,
    require_text,
    validate_expense_id,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("45.90", "45.90"),
        ("45.9", "45.90"),
        ("45.900", "45.90"),
        ("100", "100.00"),
        ("0.01", "0.01"),
        ("  12.50  ", "12.50"),
    ],
)
def test_parse_amount_accepts_and_normalises(raw: str, expected: str) -> None:
    assert str(parse_amount(raw)) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "", "abc", "0", "0.00", "-5", "-0", "1.005", "NaN", "Infinity",
        "1e3", "1,000", ".5", "12.", "1_000", "9" * 40,
    ],
)  # fmt: skip
def test_parse_amount_rejects_invalid_text(raw: str) -> None:
    with pytest.raises(ValidationError):
        parse_amount(raw)


def test_parse_amount_rejects_float() -> None:
    with pytest.raises(ValidationError):
        parse_amount(45.9)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value",
    [Decimal("-1"), Decimal("0"), Decimal("1.005"), Decimal("NaN")],
)
def test_parse_amount_rejects_invalid_decimal(value: Decimal) -> None:
    with pytest.raises(ValidationError):
        parse_amount(value)


def test_parse_amount_accepts_decimal() -> None:
    assert parse_amount(Decimal("7.5")) == Decimal("7.50")


def test_parse_amount_accepts_the_maximum() -> None:
    assert parse_amount("999999999.99") == MAX_AMOUNT
    assert parse_amount(MAX_AMOUNT) == MAX_AMOUNT


@pytest.mark.parametrize("raw", ["1000000000", "1000000000.00", "9" * 40])
def test_parse_amount_rejects_amounts_above_the_maximum(raw: str) -> None:
    with pytest.raises(ValidationError, match=r"more than 999,999,999\.99"):
        parse_amount(raw)
    with pytest.raises(ValidationError, match=r"more than 999,999,999\.99"):
        parse_amount(Decimal(raw))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-12-10", date(2026, 12, 10)),
        ("  2026-12-10 ", date(2026, 12, 10)),
        ("2024-02-29", date(2024, 2, 29)),
        ("2026-01-01", date(2026, 1, 1)),
        ("2026-12-31", date(2026, 12, 31)),
    ],
)
def test_parse_date_accepts_valid(raw: str, expected: date) -> None:
    assert parse_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "", "2026-02-30", "2025-02-29", "2026-13-01", "2026-00-10",
        "10/12/2026", "2026-1-5", "20261210", "2026-W50-4",
    ],
)  # fmt: skip
def test_parse_date_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValidationError):
        parse_date(raw)


def test_ensure_date_rejects_non_dates() -> None:
    assert ensure_date(date(2026, 12, 10)) == date(2026, 12, 10)
    with pytest.raises(ValidationError):
        ensure_date("2026-12-10")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ensure_date(datetime(2026, 12, 10, 9, 30))


def test_require_text_strips_whitespace() -> None:
    assert require_text("  Food  ", "Category") == "Food"


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_require_text_rejects_blank(value: str) -> None:
    with pytest.raises(ValidationError, match="Category"):
        require_text(value, "Category")


def test_require_text_rejects_non_text() -> None:
    with pytest.raises(ValidationError):
        require_text(None, "Category")  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["EXP-0001", "EXP-9999", "EXP-10000", " EXP-0042 "])
def test_validate_expense_id_accepts_valid(value: str) -> None:
    assert validate_expense_id(value) == value.strip()


@pytest.mark.parametrize(
    "value", ["", "exp-0001", "EXP-1", "EXP-ABCD", "EXP-0001x", "EXP-0001\nX", "0001"]
)
def test_validate_expense_id_rejects_invalid(value: str) -> None:
    with pytest.raises(ValidationError):
        validate_expense_id(value)
