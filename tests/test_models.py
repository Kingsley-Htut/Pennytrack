import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from pennytrack.models import Expense, next_expense_id
from pennytrack.validation import ValidationError


def make_expense(**overrides: object) -> Expense:
    fields: dict[str, object] = {
        "id": "EXP-0001",
        "date": date(2026, 12, 10),
        "amount": Decimal("45.90"),
        "category": "Food",
        "description": "Weekly groceries",
    }
    fields.update(overrides)
    return Expense(**fields)  # type: ignore[arg-type]


def test_valid_expense_keeps_its_values() -> None:
    expense = make_expense()
    assert expense.id == "EXP-0001"
    assert expense.date == date(2026, 12, 10)
    assert expense.amount == Decimal("45.90")
    assert expense.category == "Food"
    assert expense.description == "Weekly groceries"


def test_text_fields_are_trimmed() -> None:
    expense = make_expense(category="  Food ", description="  Lunch  ")
    assert expense.category == "Food"
    assert expense.description == "Lunch"


def test_amount_is_normalised_to_two_places() -> None:
    assert str(make_expense(amount=Decimal("45.9")).amount) == "45.90"


def test_expense_is_immutable() -> None:
    expense = make_expense()
    with pytest.raises(dataclasses.FrozenInstanceError):
        expense.category = "Travel"  # type: ignore[misc]


def test_replace_creates_new_validated_expense() -> None:
    original = make_expense()
    updated = dataclasses.replace(original, category="Travel")
    assert updated.category == "Travel"
    assert original.category == "Food"
    with pytest.raises(ValidationError):
        dataclasses.replace(original, amount=Decimal("0"))


def test_equal_expenses_compare_equal() -> None:
    assert make_expense() == make_expense()
    assert make_expense() != make_expense(id="EXP-0002")


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": "bad"},
        {"id": ""},
        {"date": "2026-12-10"},
        {"amount": Decimal("0")},
        {"amount": Decimal("-3.00")},
        {"amount": 45.9},
        {"amount": Decimal("1.005")},
        {"category": "   "},
        {"description": ""},
    ],
)
def test_invalid_fields_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_expense(**overrides)


def test_decimal_arithmetic_is_exact() -> None:
    amounts = [make_expense(amount=Decimal("0.10")).amount] * 3
    assert sum(amounts, Decimal("0")) == Decimal("0.30")
    # The float equivalent is not exact, which is why we never use floats.
    assert 0.1 + 0.1 + 0.1 != 0.3


def test_next_expense_id_starts_at_one() -> None:
    assert next_expense_id([]) == "EXP-0001"


def test_next_expense_id_uses_highest_plus_one() -> None:
    assert next_expense_id(["EXP-0001", "EXP-0007", "EXP-0003"]) == "EXP-0008"


def test_next_expense_id_never_reuses_after_a_gap() -> None:
    assert next_expense_id(["EXP-0002"]) == "EXP-0003"


def test_next_expense_id_grows_past_four_digits() -> None:
    assert next_expense_id(["EXP-9999"]) == "EXP-10000"


def test_next_expense_id_rejects_malformed_existing_ids() -> None:
    with pytest.raises(ValidationError):
        next_expense_id(["EXP-0001", "oops"])
