"""Tests for exact conversion between Decimal amounts and integer cents."""

from decimal import Decimal

import pytest

from pennytrack.money import from_cents, to_cents
from pennytrack.validation import ValidationError


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("0", 0),
        ("0.01", 1),
        ("12.10", 1210),
        ("12.1", 1210),
        ("12.100", 1210),
        ("999999999.99", 99_999_999_999),
        ("1E+2", 10_000),
        ("-3.50", -350),
    ],
)
def test_to_cents_converts_exactly(text: str, cents: int) -> None:
    assert to_cents(Decimal(text)) == cents


@pytest.mark.parametrize(
    "value",
    [
        Decimal("1.005"),
        Decimal("0.001"),
        Decimal("12.101"),
        Decimal("1E-999999"),
        Decimal("1E+999999"),
        Decimal("100000000000000000000"),
        12.5,
        "12.10",
        5,
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
)
def test_to_cents_rejects_what_cannot_be_stored_exactly(value: object) -> None:
    with pytest.raises(ValidationError):
        to_cents(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("cents", "text"),
    [
        (0, "0.00"),
        (1, "0.01"),
        (5, "0.05"),
        (99, "0.99"),
        (100, "1.00"),
        (1210, "12.10"),
        (99_999_999_999, "999999999.99"),
        (-350, "-3.50"),
    ],
)
def test_from_cents_always_has_two_decimal_places(cents: int, text: str) -> None:
    assert str(from_cents(cents)) == text


@pytest.mark.parametrize("value", [12.5, "1210", True])
def test_from_cents_rejects_non_integers(value: object) -> None:
    with pytest.raises(ValidationError):
        from_cents(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("text", ["0.01", "0.10", "12.10", "999999999.99"])
def test_round_trip_keeps_the_exact_value(text: str) -> None:
    assert str(from_cents(to_cents(Decimal(text)))) == text
