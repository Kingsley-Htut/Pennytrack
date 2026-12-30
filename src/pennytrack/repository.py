"""The storage interface that services depend on.

This module sits below services and above any storage technology. It holds the
interface (a Protocol) and the errors every implementation raises, so JSON,
SQLite and test fakes can be swapped without the services noticing.
"""

from collections.abc import Iterable, Sequence
from typing import Protocol

from pennytrack.budgets import BudgetChange
from pennytrack.models import Expense, NewExpense


class StorageError(Exception):
    """Raised when expenses cannot be read from or written to storage."""


class LimitReachedError(Exception):
    """Raised when an account may not keep or do more. Nothing was changed.

    Only the hosted edition has limits (ADR 0046). ``seconds`` says when it is
    possible again, if time alone helps.
    """

    def __init__(self, message: str, *, seconds: int | None = None) -> None:
        super().__init__(message)
        self.seconds = seconds


class ExpenseNotFoundError(LookupError):
    """Raised when no expense exists with the requested ID."""

    def __init__(self, expense_id: str) -> None:
        super().__init__(f"No expense with ID {expense_id}.")
        self.expense_id = expense_id


class ExpenseChangedError(Exception):
    """Raised when an expense changed after the person who changes it saw it.

    Only the hosted edition looks for this (ADR 0039).
    """

    def __init__(self, expense_id: str) -> None:
        super().__init__(
            f"Expense {expense_id} changed after you read it. Nothing was saved."
        )
        self.expense_id = expense_id


def find_index(expenses: Sequence[Expense], expense_id: str) -> int:
    """Return the position of an expense by ID, or raise ExpenseNotFoundError."""
    for index, expense in enumerate(expenses):
        if expense.id == expense_id:
            return index
    raise ExpenseNotFoundError(expense_id)


class ExpenseRepository(Protocol):
    """What the services need from storage.

    Every implementation must pass tests/test_repository_contract.py. IDs
    passed in have already been validated by the service; an ID that matches
    nothing raises ExpenseNotFoundError. A failed write raises StorageError
    and leaves the stored data unchanged.
    """

    def list_all(self) -> list[Expense]:
        """Return every expense as a new list.

        New expenses go last and updates keep their place.
        """

    def get(self, expense_id: str) -> Expense:
        """Return one expense, or raise ExpenseNotFoundError."""

    def add(self, new_expense: NewExpense) -> Expense:
        """Store a new expense under the next free ID and return it.

        The next free ID is one higher than the highest existing ID number,
        as in 1.0, so the ID of a deleted middle expense is never reused.
        """

    def update(self, expense: Expense) -> None:
        """Replace the stored expense with the same ID, keeping its place.

        Raises ExpenseNotFoundError if there is none.
        """

    def delete(self, expense_id: str) -> Expense:
        """Remove an expense and return it, or raise ExpenseNotFoundError."""

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        """Store several new expenses as one change and return them in order.

        They get consecutive IDs after the highest existing one, exactly as if
        add() had been called for each. Either all are stored or, if the write
        fails, none are (StorageError). An empty input changes nothing.
        """


class BudgetRepository(Protocol):
    """What the budget service needs from storage.

    A failed write raises StorageError and leaves the stored data unchanged.
    """

    def list_budget_changes(self) -> list[BudgetChange]:
        """Return every stored budget change, oldest month first."""

    def save_budget_change(self, change: BudgetChange) -> None:
        """Store a change, replacing one for the same budget and month.

        Budgets are matched ignoring case. A category of None is the overall
        budget.
        """


class CategoryRepository(Protocol):
    """What the category service needs from storage: custom names only."""

    def list_custom_categories(self) -> list[str]:
        """Return the custom category names in the order they were added."""

    def add_custom_category(self, name: str) -> None:
        """Store a custom category name, or raise StorageError."""


class SettingsRepository(Protocol):
    """What the settings service needs from storage: text values by name."""

    def get_setting(self, key: str) -> str | None:
        """Return a stored setting, or None if it has never been set."""

    def save_setting(self, key: str, value: str) -> None:
        """Store a setting, replacing any earlier value, or raise StorageError."""
