"""Application use cases: managing expenses through a repository."""

import dataclasses
import datetime
import operator
from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Protocol

from pennytrack.models import Expense, next_expense_id
from pennytrack.validation import (
    ValidationError,
    ensure_date,
    require_text,
    validate_expense_id,
)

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

SORT_FIELDS = ("date", "amount")
_SORT_KEYS: dict[str, Callable[[Expense], object]] = {
    "date": operator.attrgetter("date"),
    "amount": operator.attrgetter("amount"),
}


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


def _id_number(expense: Expense) -> int:
    return int(expense.id.removeprefix("EXP-"))


def search_expenses(expenses: Iterable[Expense], query: str) -> list[Expense]:
    """Return expenses whose ID, description or category contains the query.

    Matching ignores case. The input is not modified; a new list is returned.
    """
    needle = require_text(query, "Search text").casefold()
    return [
        expense
        for expense in expenses
        if needle in expense.id.casefold()
        or needle in expense.description.casefold()
        or needle in expense.category.casefold()
    ]


def _check_amount_bound(value: Decimal | None, name: str) -> None:
    if value is None:
        return
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal.")


def filter_expenses(
    expenses: Iterable[Expense],
    *,
    start: datetime.date | None = None,
    end: datetime.date | None = None,
    category: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
) -> list[Expense]:
    """Return expenses matching every given criterion (bounds are inclusive).

    Criteria left as None are ignored. The input is not modified.
    """
    if start is not None:
        ensure_date(start)
    if end is not None:
        ensure_date(end)
    if start is not None and end is not None and start > end:
        raise ValidationError("The start date cannot be after the end date.")
    _check_amount_bound(min_amount, "Minimum amount")
    _check_amount_bound(max_amount, "Maximum amount")
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise ValidationError("The minimum amount cannot exceed the maximum.")
    wanted = None if category is None else require_text(category, "Category")
    wanted_folded = None if wanted is None else wanted.casefold()

    def keep(expense: Expense) -> bool:
        return (
            (start is None or expense.date >= start)
            and (end is None or expense.date <= end)
            and (wanted_folded is None or expense.category.casefold() == wanted_folded)
            and (min_amount is None or expense.amount >= min_amount)
            and (max_amount is None or expense.amount <= max_amount)
        )

    return [expense for expense in expenses if keep(expense)]


def sort_expenses(
    expenses: Iterable[Expense], by: str = "date", *, descending: bool = False
) -> list[Expense]:
    """Return expenses sorted by "date" or "amount" as a new list.

    Ties are always broken by ID number, ascending, so output is deterministic.
    """
    key = _SORT_KEYS.get(by)
    if key is None:
        raise ValidationError(
            f"Sort field must be one of: {', '.join(SORT_FIELDS)} (got {by!r})."
        )
    # Python's sort is stable, even with reverse=True: equal keys keep their
    # existing order. Sorting by ID first therefore fixes the tie-break.
    by_id = sorted(expenses, key=_id_number)
    return sorted(by_id, key=key, reverse=descending)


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

    def find_expenses(
        self,
        *,
        text: str | None = None,
        start: datetime.date | None = None,
        end: datetime.date | None = None,
        category: str | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        sort_by: str = "date",
        descending: bool = False,
    ) -> list[Expense]:
        """Search, filter and sort in one step. Stored data is never changed."""
        results = self._load()
        if text is not None:
            results = search_expenses(results, text)
        results = filter_expenses(
            results,
            start=start,
            end=end,
            category=category,
            min_amount=min_amount,
            max_amount=max_amount,
        )
        return sort_expenses(results, sort_by, descending=descending)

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
