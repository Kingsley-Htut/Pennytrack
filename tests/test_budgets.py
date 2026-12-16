"""Tests for budget models and alert calculations."""

import datetime
from decimal import Decimal

import pytest

from pennytrack.budgets import (
    AlertLevel,
    BudgetChange,
    BudgetStatus,
    Month,
    alert_level,
    budget_statuses,
    budgets_in_effect,
)
from pennytrack.models import Expense
from pennytrack.validation import ValidationError

JAN = Month(2027, 1)
FEB = Month(2027, 2)
MAR = Month(2027, 3)


def change(
    amount: str | None, start: Month = JAN, category: str | None = "Groceries"
) -> BudgetChange:
    value = None if amount is None else Decimal(amount)
    return BudgetChange(category, start, value)


def expense(number: int, amount: str, category: str, month: int = 1) -> Expense:
    return Expense(
        id=f"EXP-{number:04d}",
        date=datetime.date(2027, month, 15),
        amount=Decimal(amount),
        category=category,
        description="Synthetic",
    )


@pytest.mark.parametrize(
    ("budget", "spent", "level"),
    [
        ("200.00", "0.00", AlertLevel.OK),
        ("200.00", "159.99", AlertLevel.OK),
        ("200.00", "160.00", AlertLevel.APPROACHING),
        ("200.00", "200.00", AlertLevel.APPROACHING),
        ("200.00", "200.01", AlertLevel.EXCEEDED),
        ("33.33", "26.66", AlertLevel.OK),
        ("33.33", "26.67", AlertLevel.APPROACHING),
    ],
)
def test_alert_levels_match_the_requirements(
    budget: str, spent: str, level: AlertLevel
) -> None:
    assert alert_level(Decimal(budget), Decimal(spent)) is level


def test_remaining_and_percentage_used() -> None:
    status = BudgetStatus("Food", Decimal("200.00"), Decimal("200.01"))
    assert status.remaining == Decimal("-0.01")
    assert status.percent_used == 100
    almost = BudgetStatus("Food", Decimal("200.00"), Decimal("159.99"))
    assert almost.percent_used == 79


def test_month_parses_prints_and_orders() -> None:
    assert Month.parse("2027-03") == MAR
    assert str(MAR) == "2027-03"
    assert Month(2026, 12) < JAN < FEB
    assert Month.of(datetime.date(2027, 2, 28)) == FEB


@pytest.mark.parametrize("text", ["", "2027-13", "2027-00", "2027-1", "01-2027"])
def test_bad_months_are_refused(text: str) -> None:
    with pytest.raises(ValidationError):
        Month.parse(text)


@pytest.mark.parametrize("amount", ["0", "-1", "1.005"])
def test_bad_budget_amounts_are_refused(amount: str) -> None:
    with pytest.raises(ValidationError):
        change(amount)


def test_an_empty_category_is_refused() -> None:
    with pytest.raises(ValidationError):
        change("10", category="  ")


def test_a_later_change_keeps_earlier_months() -> None:
    changes = [change("350", MAR), change("300", JAN)]
    assert budgets_in_effect(changes, Month(2026, 12)) == []
    assert budgets_in_effect(changes, FEB)[0].amount == Decimal("300.00")
    assert budgets_in_effect(changes, MAR)[0].amount == Decimal("350.00")


def test_a_budget_can_be_stopped_and_restarted() -> None:
    changes = [change("300", JAN), change(None, FEB), change("100", MAR)]
    assert len(budgets_in_effect(changes, JAN)) == 1
    assert budgets_in_effect(changes, FEB) == []
    assert budgets_in_effect(changes, MAR)[0].amount == Decimal("100.00")


def test_two_changes_for_one_budget_and_month_are_refused() -> None:
    changes = [change("300"), change("400", category="groceries")]
    with pytest.raises(ValidationError, match="same budget"):
        budgets_in_effect(changes, JAN)


def test_overall_comes_first_then_categories_by_name() -> None:
    changes = [
        change("10", category="travel"),
        change("10", category="Food"),
        change("10", category=None),
    ]
    names = [c.category for c in budgets_in_effect(changes, JAN)]
    assert names == [None, "Food", "travel"]


def test_statuses_count_the_right_expenses() -> None:
    changes = [change("100"), change("500", category=None)]
    expenses = [
        expense(1, "50.00", "groceries"),
        expense(2, "35.00", "GROCERIES"),
        expense(3, "20.00", "Travel"),
        expense(4, "999.00", "Groceries", month=2),
    ]
    overall, groceries = budget_statuses(changes, expenses, JAN)
    assert overall.spent == Decimal("105.00")
    assert groceries.spent == Decimal("85.00")
    assert groceries.level is AlertLevel.APPROACHING


def test_a_budget_with_no_spending_is_ok() -> None:
    status = budget_statuses([change("100")], [], JAN)[0]
    assert status.spent == Decimal("0.00")
    assert status.level is AlertLevel.OK
    assert status.percent_used == 0
