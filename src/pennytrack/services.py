"""Application use cases: managing expenses through a repository."""

import dataclasses
import datetime
from collections.abc import Iterable
from decimal import Decimal
from typing import Protocol

from pennytrack.models import Expense, next_expense_id
from pennytrack.validation import ValidationError, validate_expense_id

DEFAULT_CATEGORIES = (
    "Food",
    "Transport",
    "Housing",
    "Utilities",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)


class ExpenseRepository(Protocol):
    """What the service needs from storage.

    JsonExpenseRepository satisfies this, and so can any test fake with the
    same two methods. A Protocol describes behaviour, not inheritance.
    """

    def load(self) -> list[Expense]: ...

    def save(self, expenses: Iterable[Expense]) -> None: ...


class ExpenseNotFoundError(LookupError):
    """Raised when no expense exists with the requested ID."""


def _find_index(expenses: list[Expense], expense_id: str) -> int:
    for index, expense in enumerate(expenses):
        if expense.id == expense_id:
            return index
    raise ExpenseNotFoundError(f"No expense with ID {expense_id}.")


class ExpenseService:
    """Create, read, update and delete expenses.

    The service holds no copy of the data. Every operation loads from the
    repository and every change saves back, so the repository stays the single
    source of truth and a failed save changes nothing.
    """

    def __init__(self, repository: ExpenseRepository) -> None:
        self._repository = repository

    def add_expense(
        self,
        expense_date: datetime.date,
        amount: Decimal,
        category: str,
        description: str,
    ) -> Expense:
        """Create an expense with the next free ID and save it."""
        expenses = self._load()
        expense = Expense(
            id=next_expense_id(e.id for e in expenses),
            date=expense_date,
            amount=amount,
            category=category,
            description=description,
        )
        self._repository.save([*expenses, expense])
        return expense

    def get_expense(self, expense_id: str) -> Expense:
        """Return one expense, or raise ExpenseNotFoundError."""
        wanted = validate_expense_id(expense_id)
        expenses = self._load()
        return expenses[_find_index(expenses, wanted)]

    def list_expenses(self) -> list[Expense]:
        """Return all expenses in stored order, as a new list."""
        return self._load()

    def update_expense(
        self,
        expense_id: str,
        *,
        expense_date: datetime.date | None = None,
        amount: Decimal | None = None,
        category: str | None = None,
        description: str | None = None,
    ) -> Expense:
        """Change the given fields of an expense and save it.

        Fields left as None are unchanged. The expense keeps its ID and its
        position in the list.
        """
        changes: dict[str, object] = {}
        if expense_date is not None:
            changes["date"] = expense_date
        if amount is not None:
            changes["amount"] = amount
        if category is not None:
            changes["category"] = category
        if description is not None:
            changes["description"] = description
        if not changes:
            raise ValidationError("Nothing to update.")

        wanted = validate_expense_id(expense_id)
        expenses = self._load()
        index = _find_index(expenses, wanted)
        # replace() builds a new Expense, so all validation runs again.
        updated = dataclasses.replace(expenses[index], **changes)
        expenses[index] = updated
        self._repository.save(expenses)
        return updated

    def delete_expense(self, expense_id: str) -> Expense:
        """Remove an expense and return it.

        Asking the user to confirm is the CLI's job, not the service's.
        """
        wanted = validate_expense_id(expense_id)
        expenses = self._load()
        removed = expenses.pop(_find_index(expenses, wanted))
        self._repository.save(expenses)
        return removed

    def list_categories(self) -> list[str]:
        """Return the default categories plus any in use, sorted."""
        used = {expense.category for expense in self._load()}
        return sorted(set(DEFAULT_CATEGORIES) | used, key=str.casefold)

    def _load(self) -> list[Expense]:
        # Always hand back a fresh list so callers can never alter the
        # repository's own data by accident.
        return list(self._repository.load())
