"""Test doubles shared by several test modules."""

from collections.abc import Iterable

from pennytrack.models import Expense, NewExpense, assign_ids, next_expense_id
from pennytrack.repository import StorageError, find_index


class InMemoryRepository:
    """An ExpenseRepository that keeps its expenses in a list.

    Setting fail_on_save makes every write raise StorageError before anything
    changes, to test how callers cope with a failing disk. save_calls counts
    the writes that succeeded.
    """

    def __init__(self) -> None:
        self.expenses: list[Expense] = []
        self.fail_on_save = False
        self.save_calls = 0

    def list_all(self) -> list[Expense]:
        return list(self.expenses)

    def get(self, expense_id: str) -> Expense:
        return self.expenses[find_index(self.expenses, expense_id)]

    def add(self, new_expense: NewExpense) -> Expense:
        self._check_writable()
        expense = new_expense.with_id(next_expense_id(e.id for e in self.expenses))
        self.expenses.append(expense)
        self.save_calls += 1
        return expense

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        drafts = list(new_expenses)
        if not drafts:
            return []
        self._check_writable()
        added = assign_ids((e.id for e in self.expenses), drafts)
        self.expenses.extend(added)
        self.save_calls += 1
        return added

    def update(self, expense: Expense) -> None:
        index = find_index(self.expenses, expense.id)
        self._check_writable()
        self.expenses[index] = expense
        self.save_calls += 1

    def delete(self, expense_id: str) -> Expense:
        index = find_index(self.expenses, expense_id)
        self._check_writable()
        removed = self.expenses.pop(index)
        self.save_calls += 1
        return removed

    def _check_writable(self) -> None:
        if self.fail_on_save:
            raise StorageError("disk full")
