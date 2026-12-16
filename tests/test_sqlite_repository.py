"""Tests for the SQLite expense repository.

The behaviour shared by every repository is in test_repository_contract.py.
These tests cover what is specific to SQLite: how money and IDs are stored,
and how damaged, newer or read-only databases are handled.
"""

import contextlib
import datetime
import sqlite3
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.migrations import MIGRATIONS, DatabaseTooNewError, open_database
from pennytrack.models import Expense, NewExpense
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.validation import ValidationError


def make_draft(amount: str = "5.00") -> NewExpense:
    return NewExpense(
        date=datetime.date(2026, 12, 10),
        amount=Decimal(amount),
        category="Food",
        description="Lunch",
    )


def make_expense(expense_id: str = "EXP-0001") -> Expense:
    return make_draft().with_id(expense_id)


def query(path: Path, sql: str) -> list[tuple[object, ...]]:
    with contextlib.closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql).fetchall()


OPERATIONS: dict[str, Callable[[SqliteExpenseRepository], object]] = {
    "list_all": lambda repo: repo.list_all(),
    "get": lambda repo: repo.get("EXP-0001"),
    "add": lambda repo: repo.add(make_draft()),
    "update": lambda repo: repo.update(make_expense()),
    "delete": lambda repo: repo.delete("EXP-0001"),
}


def test_creating_the_repository_does_no_file_work(tmp_path: Path) -> None:
    path = tmp_path / "data" / "expenses.db"
    SqliteExpenseRepository(path)
    assert not path.parent.exists()


def test_path_is_exposed(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    assert SqliteExpenseRepository(path).path == path


def test_first_use_creates_the_database_at_the_latest_version(
    tmp_path: Path,
) -> None:
    path = tmp_path / "expenses.db"
    SqliteExpenseRepository(path).add(make_draft())
    assert query(path, "PRAGMA user_version") == [(MIGRATIONS[-1].version,)]


def test_amount_is_stored_as_integer_cents(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    SqliteExpenseRepository(path).add(make_draft("12.10"))
    rows = query(path, "SELECT amount_cents, typeof(amount_cents) FROM expenses")
    assert rows == [(1210, "integer")]


def test_id_is_stored_as_an_integer_and_shown_as_exp_format(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    expense = SqliteExpenseRepository(path).add(make_draft())
    assert expense.id == "EXP-0001"
    assert query(path, "SELECT id, typeof(id) FROM expenses") == [(1, "integer")]


def test_data_persists_across_repository_instances(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    added = SqliteExpenseRepository(path).add(make_draft("45.90"))
    assert SqliteExpenseRepository(path).list_all() == [added]


@pytest.mark.parametrize("operation", OPERATIONS)
def test_a_file_that_is_not_a_database_is_refused_and_untouched(
    tmp_path: Path, operation: str
) -> None:
    path = tmp_path / "expenses.db"
    path.write_bytes(b"not sqlite " * 200)
    before = path.read_bytes()
    with pytest.raises(StorageError):
        OPERATIONS[operation](SqliteExpenseRepository(path))
    assert path.read_bytes() == before


def test_a_newer_database_is_refused_and_untouched(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    with contextlib.closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA user_version = 99")
    before = path.read_bytes()
    with pytest.raises(DatabaseTooNewError):
        SqliteExpenseRepository(path).list_all()
    assert path.read_bytes() == before


@pytest.mark.parametrize("operation", ["add", "update", "delete"])
def test_a_failed_write_raises_and_changes_nothing(
    tmp_path: Path, operation: str
) -> None:
    path = tmp_path / "expenses.db"
    repo = SqliteExpenseRepository(path)
    original = repo.add(make_draft())
    path.chmod(0o444)
    try:
        with pytest.raises(StorageError):
            OPERATIONS[operation](repo)
    finally:
        path.chmod(0o644)
    assert repo.list_all() == [original]


def test_an_invalid_stored_row_raises_storage_error(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    repo = SqliteExpenseRepository(path)
    repo.add(make_draft())
    with contextlib.closing(sqlite3.connect(path)) as connection:
        # Passes the schema's date pattern but is not a real calendar date.
        connection.execute("UPDATE expenses SET date = '2026-13-45'")
        connection.commit()
    with pytest.raises(StorageError, match="invalid"):
        repo.list_all()


def test_list_all_is_ordered_by_id(tmp_path: Path) -> None:
    path = tmp_path / "expenses.db"
    connection = open_database(path)
    for row_id in (5, 2):
        connection.execute(
            "INSERT INTO expenses (id, date, amount_cents, category, description) "
            "VALUES (?, '2026-12-10', 100, 'Food', 'Lunch')",
            (row_id,),
        )
    connection.close()
    ids = [e.id for e in SqliteExpenseRepository(path).list_all()]
    assert ids == ["EXP-0002", "EXP-0005"]


@pytest.mark.parametrize("operation", ["get", "delete"])
def test_an_id_too_big_for_sqlite_is_rejected_cleanly(
    tmp_path: Path, operation: str
) -> None:
    # Either "not found" or "malformed ID" is acceptable; an OverflowError
    # escaping from the database layer is not.
    repo = SqliteExpenseRepository(tmp_path / "expenses.db")
    action = {"get": repo.get, "delete": repo.delete}[operation]
    with pytest.raises((ExpenseNotFoundError, ValidationError)):
        action("EXP-" + "9" * 25)
