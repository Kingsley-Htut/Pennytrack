"""JSON-specific behaviour of the repository interface.

The shared contract lives in test_repository_contract.py. These tests cover
what only a file-backed repository can get wrong: unreadable files, files that
do not exist yet and failed writes.
"""

import datetime
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.models import Expense, NewExpense
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.storage import JsonExpenseRepository


def make_expense(expense_id: str = "EXP-0001") -> Expense:
    return Expense(
        id=expense_id,
        date=datetime.date(2026, 12, 10),
        amount=Decimal("45.90"),
        category="Food",
        description="Weekly groceries",
    )


def make_draft() -> NewExpense:
    return NewExpense(
        date=datetime.date(2026, 12, 10),
        amount=Decimal("5.00"),
        category="Food",
        description="Lunch",
    )


OPERATIONS: dict[str, Callable[[JsonExpenseRepository], object]] = {
    "list_all": lambda repo: repo.list_all(),
    "get": lambda repo: repo.get("EXP-0001"),
    "add": lambda repo: repo.add(make_draft()),
    "update": lambda repo: repo.update(make_expense()),
    "delete": lambda repo: repo.delete("EXP-0001"),
}


@pytest.mark.parametrize("operation", OPERATIONS)
def test_corrupt_file_raises_storage_error_and_is_left_alone(
    tmp_path: Path, operation: str
) -> None:
    path = tmp_path / "expenses.json"
    path.write_text("{ broken", encoding="utf-8")
    with pytest.raises(StorageError):
        OPERATIONS[operation](JsonExpenseRepository(path))
    assert path.read_text(encoding="utf-8") == "{ broken"


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_changing_an_unknown_expense_does_not_create_the_file(
    tmp_path: Path, operation: str
) -> None:
    path = tmp_path / "expenses.json"
    with pytest.raises(ExpenseNotFoundError):
        OPERATIONS[operation](JsonExpenseRepository(path))
    assert not path.exists()


def test_add_continues_after_the_highest_id_in_the_file(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([make_expense("EXP-0007")])
    added = repo.add(make_draft())
    assert added.id == "EXP-0008"
    assert [e.id for e in repo.list_all()] == ["EXP-0007", "EXP-0008"]


def test_add_to_an_unwritable_location_raises_storage_error(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a folder", encoding="utf-8")
    repo = JsonExpenseRepository(blocker / "expenses.json")
    with pytest.raises(StorageError):
        repo.add(make_draft())
