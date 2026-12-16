"""Tests for the budget service, using in-memory stand-ins for storage."""

import datetime
from decimal import Decimal

import pytest

from pennytrack.budget_service import BudgetService
from pennytrack.budgets import AlertLevel, BudgetChange, Month
from pennytrack.models import Expense
from pennytrack.validation import ValidationError

JAN = Month(2027, 1)
FEB = Month(2027, 2)
MAR = Month(2027, 3)


class FakeExpenses:
    """Just enough of an expense repository for the budget service."""

    def __init__(self, *expenses: Expense) -> None:
        self._expenses = list(expenses)

    def list_all(self) -> list[Expense]:
        return list(self._expenses)


class FakeBudgets:
    """Keeps budget changes in a list and replaces a change for the same month."""

    def __init__(self) -> None:
        self.changes: list[BudgetChange] = []

    def list_budget_changes(self) -> list[BudgetChange]:
        return list(self.changes)

    def save_budget_change(self, change: BudgetChange) -> None:
        self.changes = [c for c in self.changes if _key(c) != _key(change)]
        self.changes.append(change)


def _key(change: BudgetChange) -> tuple[str | None, Month]:
    name = None if change.category is None else change.category.casefold()
    return name, change.effective_from


def expense(number: int, amount: str, category: str, month: int = 1) -> Expense:
    return Expense(
        id=f"EXP-{number:04d}",
        date=datetime.date(2027, month, 15),
        amount=Decimal(amount),
        category=category,
        description="Synthetic",
    )


def make(*expenses: Expense) -> tuple[BudgetService, FakeBudgets]:
    budgets = FakeBudgets()
    return BudgetService(FakeExpenses(*expenses), budgets), budgets


def test_set_budget_stores_a_trimmed_change() -> None:
    service, budgets = make()
    result = service.set_budget("  Groceries ", Decimal("300"), JAN)
    assert result == BudgetChange("Groceries", JAN, Decimal("300.00"))
    assert budgets.changes == [result]


def test_setting_the_same_month_again_replaces_the_change() -> None:
    service, budgets = make()
    service.set_budget("Groceries", Decimal("300"), JAN)
    service.set_budget("groceries", Decimal("400"), JAN)
    assert len(budgets.changes) == 1
    assert budgets.changes[0].amount == Decimal("400.00")


def test_a_bad_amount_is_refused_and_nothing_is_saved() -> None:
    service, budgets = make()
    with pytest.raises(ValidationError):
        service.set_budget("Groceries", Decimal("0"), JAN)
    assert budgets.changes == []


def test_statuses_use_the_stored_budgets_and_expenses() -> None:
    service, _ = make(expense(1, "85.00", "Groceries"), expense(2, "10.00", "Fun"))
    service.set_budget("Groceries", Decimal("100"), JAN)
    service.set_budget(None, Decimal("500"), JAN)
    overall, groceries = service.statuses(JAN)
    assert overall.category is None
    assert overall.spent == Decimal("95.00")
    assert overall.level is AlertLevel.OK
    assert groceries.spent == Decimal("85.00")
    assert groceries.level is AlertLevel.APPROACHING


def test_stopping_ends_the_budget_from_that_month_only() -> None:
    service, _ = make()
    service.set_budget("Groceries", Decimal("300"), JAN)
    service.stop_budget("Groceries", FEB)
    assert len(service.statuses(JAN)) == 1
    assert service.statuses(FEB) == []
    assert service.statuses(MAR) == []


def test_a_stopped_budget_can_be_started_again() -> None:
    service, _ = make()
    service.set_budget("Groceries", Decimal("300"), JAN)
    service.stop_budget("Groceries", FEB)
    service.set_budget("Groceries", Decimal("150"), MAR)
    assert service.statuses(FEB) == []
    assert service.statuses(MAR)[0].amount == Decimal("150.00")


def test_stopping_a_budget_that_is_not_running_is_refused() -> None:
    service, budgets = make()
    with pytest.raises(ValidationError, match="no 'Groceries' budget"):
        service.stop_budget("Groceries", JAN)
    service.set_budget("Groceries", Decimal("300"), FEB)
    with pytest.raises(ValidationError, match="to stop"):
        service.stop_budget("Groceries", JAN)
    assert len(budgets.changes) == 1


def test_the_overall_budget_can_be_stopped() -> None:
    service, _ = make()
    with pytest.raises(ValidationError, match="no overall budget"):
        service.stop_budget(None, JAN)
    service.set_budget(None, Decimal("500"), JAN)
    service.stop_budget(None, FEB)
    assert service.statuses(FEB) == []


def test_list_changes_returns_what_is_stored() -> None:
    service, budgets = make()
    service.set_budget("Groceries", Decimal("300"), JAN)
    assert service.list_changes() == budgets.changes
