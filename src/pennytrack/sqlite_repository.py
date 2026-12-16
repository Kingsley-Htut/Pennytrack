"""SQLite implementation of the expense repository (ADR 0006 and ADR 0008).

Where this fits: services call the ExpenseRepository interface, and this class
is one implementation of it. It uses hand-written, parameterised SQL and the
schema from migrations.py. Amounts are stored as integer cents and converted
only through money.py.

Every operation opens the database through open_database(), so a schema that
needs upgrading is always upgraded (with a backup) before it is used, and a
newer or damaged database is refused. Creating the repository does no file
work; the database file is created on first use.
"""

import contextlib
import datetime
import sqlite3
from collections.abc import Iterable, Iterator
from pathlib import Path

from pennytrack.migrations import open_database
from pennytrack.models import (
    Expense,
    NewExpense,
    format_expense_id,
    parse_expense_id,
)
from pennytrack.money import from_cents, to_cents
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.validation import ValidationError, validate_expense_id

_SELECT_ALL = (
    "SELECT id, date, amount_cents, category, description FROM expenses ORDER BY id"
)
_SELECT_ONE = (
    "SELECT id, date, amount_cents, category, description FROM expenses WHERE id = ?"
)
_INSERT = (
    "INSERT INTO expenses (date, amount_cents, category, description) "
    "VALUES (?, ?, ?, ?)"
)
_UPDATE = (
    "UPDATE expenses SET date = ?, amount_cents = ?, category = ?, "
    "description = ? WHERE id = ?"
)
_DELETE = "DELETE FROM expenses WHERE id = ?"
# Largest value an SQLite INTEGER can hold. A bigger ID can never exist.
_MAX_ROW_ID = 2**63 - 1


class SqliteExpenseRepository:
    """Stores expenses in a local SQLite database file."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        """The location of the database file."""
        return self._path

    def list_all(self) -> list[Expense]:
        """Return every expense, ordered by ID."""
        with self._connection() as connection:
            rows = connection.execute(_SELECT_ALL).fetchall()
        return [self._to_expense(row) for row in rows]

    def get(self, expense_id: str) -> Expense:
        """Return one expense, or raise ExpenseNotFoundError."""
        wanted, row_id = self._locate(expense_id)
        with self._connection() as connection:
            row = connection.execute(_SELECT_ONE, (row_id,)).fetchone()
        if row is None:
            raise ExpenseNotFoundError(wanted)
        return self._to_expense(row)

    def add(self, new_expense: NewExpense) -> Expense:
        """Store a new expense; SQLite assigns the next ID (highest + 1)."""
        with self._connection() as connection, _transaction(connection):
            cursor = connection.execute(
                _INSERT,
                (
                    new_expense.date.isoformat(),
                    to_cents(new_expense.amount),
                    new_expense.category,
                    new_expense.description,
                ),
            )
            row_id = cursor.lastrowid
        if row_id is None:
            raise StorageError(f"{self._path}: the database gave no ID.")
        return new_expense.with_id(format_expense_id(row_id))

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        """Store several new expenses in one transaction; all or none are saved."""
        drafts = list(new_expenses)
        if not drafts:
            return []
        added: list[Expense] = []
        with self._connection() as connection, _transaction(connection):
            for draft in drafts:
                cursor = connection.execute(
                    _INSERT,
                    (
                        draft.date.isoformat(),
                        to_cents(draft.amount),
                        draft.category,
                        draft.description,
                    ),
                )
                if cursor.lastrowid is None:
                    raise StorageError(f"{self._path}: the database gave no ID.")
                added.append(draft.with_id(format_expense_id(cursor.lastrowid)))
        return added

    def update(self, expense: Expense) -> None:
        """Replace the stored expense with the same ID."""
        wanted, row_id = self._locate(expense.id)
        with self._connection() as connection, _transaction(connection):
            cursor = connection.execute(
                _UPDATE,
                (
                    expense.date.isoformat(),
                    to_cents(expense.amount),
                    expense.category,
                    expense.description,
                    row_id,
                ),
            )
            if cursor.rowcount == 0:
                raise ExpenseNotFoundError(wanted)

    def delete(self, expense_id: str) -> Expense:
        """Remove an expense and return it."""
        wanted, row_id = self._locate(expense_id)
        with self._connection() as connection, _transaction(connection):
            row = connection.execute(_SELECT_ONE, (row_id,)).fetchone()
            if row is None:
                raise ExpenseNotFoundError(wanted)
            connection.execute(_DELETE, (row_id,))
        return self._to_expense(row)

    @staticmethod
    def _locate(expense_id: str) -> tuple[str, int]:
        """Return the cleaned ID and its database key, or raise not found."""
        wanted = validate_expense_id(expense_id)
        row_id = parse_expense_id(wanted)
        if row_id > _MAX_ROW_ID:
            raise ExpenseNotFoundError(wanted)
        return wanted, row_id

    @contextlib.contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = open_database(self._path)
        try:
            yield connection
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot use database {self._path}: {exc}") from exc
        finally:
            connection.close()

    def _to_expense(self, row: tuple[int, str, int, str, str]) -> Expense:
        row_id, date_text, cents, category, description = row
        try:
            return Expense(
                id=format_expense_id(row_id),
                date=datetime.date.fromisoformat(date_text),
                amount=from_cents(cents),
                category=category,
                description=description,
            )
        except (ValueError, ValidationError) as exc:
            raise StorageError(
                f"{self._path}: stored expense {row_id} is invalid: {exc}"
            ) from exc


@contextlib.contextmanager
def _transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """Run the body in one transaction: commit if it ends, roll back if not."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def default_database_path() -> Path:
    """Return the default database file: ~/.pennytrack/pennytrack.db."""
    return Path.home() / ".pennytrack" / "pennytrack.db"
