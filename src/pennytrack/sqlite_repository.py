"""SQLite implementation of the expense repository (ADR 0006 and ADR 0008).

Where this fits: services call the ExpenseRepository interface, and this class
is one implementation of it. It uses hand-written, parameterised SQL and the
schema from migrations.py. Amounts are stored as integer cents and converted
only through money.py.

Every operation opens the database through open_database(), so a schema that
needs upgrading is always upgraded (with a backup) before it is used, and a
newer or damaged database is refused. Creating the repository does no file
work. The database file is created on first use, unless the repository was
made with create=False (ADR 0023).
"""

import contextlib
import datetime
import sqlite3
from collections.abc import Iterable, Iterator
from pathlib import Path

from pennytrack.budgets import BudgetChange, Month
from pennytrack.database_errors import damaged_database, database_error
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
_SELECT_BUDGET_CHANGES = (
    "SELECT category, effective_from, amount_cents FROM budget_changes "
    "ORDER BY effective_from, id"
)
_SELECT_BUDGET_IDS = "SELECT id, category FROM budget_changes WHERE effective_from = ?"
_INSERT_BUDGET = (
    "INSERT INTO budget_changes (category, effective_from, amount_cents) "
    "VALUES (?, ?, ?)"
)
_UPDATE_BUDGET = "UPDATE budget_changes SET category = ?, amount_cents = ? WHERE id = ?"
_SELECT_CATEGORIES = "SELECT name FROM categories ORDER BY id"
_INSERT_CATEGORY = "INSERT INTO categories (name) VALUES (?)"
_SELECT_SETTING = "SELECT value FROM settings WHERE key = ?"
# The key is the primary key, so REPLACE swaps the old row for the new one.
_SAVE_SETTING = "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)"
# Largest value an SQLite INTEGER can hold. A bigger ID can never exist.
_MAX_ROW_ID = 2**63 - 1


class SqliteExpenseRepository:
    """Stores expenses in a local SQLite database file."""

    def __init__(self, path: Path | str, *, create: bool = True) -> None:
        """Use the database at ``path``.

        With ``create=False``, a missing database is reported with
        DatabaseMissingError and never re-created. The menu and the web app
        use this once they have started (ADR 0023).
        """
        self._path = Path(path)
        self._create = create

    @property
    def path(self) -> Path:
        """The location of the database file."""
        return self._path

    def check(self) -> None:
        """Open the database and run SQLite's quick integrity check on it.

        It reads every page, so damage anywhere in the file is found at once
        and not later, on whichever page needs the damaged part. It takes
        well under a second for a personal expense database.
        """
        with self._connection() as connection:
            rows = connection.execute("PRAGMA quick_check").fetchall()
        if not rows == [("ok",)]:
            problem = rows[0][0] if rows else "the check gave no answer"
            raise damaged_database(self._path, problem)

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

    def list_budget_changes(self) -> list[BudgetChange]:
        """Return every stored budget change, oldest month first."""
        with self._connection() as connection:
            rows = connection.execute(_SELECT_BUDGET_CHANGES).fetchall()
        return [self._to_budget_change(row) for row in rows]

    def save_budget_change(self, change: BudgetChange) -> None:
        """Store a budget change, replacing one for the same budget and month.

        The match ignores case using casefold(), because the database's NOCASE
        rule only folds A to Z. The database index is the backstop.
        """
        month = str(change.effective_from)
        cents = None if change.amount is None else to_cents(change.amount)
        with self._connection() as connection, _transaction(connection):
            existing = connection.execute(_SELECT_BUDGET_IDS, (month,)).fetchall()
            row_id = _matching_row(existing, change.category)
            if row_id is None:
                connection.execute(_INSERT_BUDGET, (change.category, month, cents))
            else:
                connection.execute(_UPDATE_BUDGET, (change.category, cents, row_id))

    def list_custom_categories(self) -> list[str]:
        """Return the custom category names, in the order they were added."""
        with self._connection() as connection:
            rows = connection.execute(_SELECT_CATEGORIES).fetchall()
        return [name for (name,) in rows]

    def add_custom_category(self, name: str) -> None:
        """Store a custom category name; a duplicate ignoring A-Z case fails."""
        with self._connection() as connection, _transaction(connection):
            connection.execute(_INSERT_CATEGORY, (name,))

    def get_setting(self, key: str) -> str | None:
        """Return a stored setting, or None if it has never been set."""
        with self._connection() as connection:
            row = connection.execute(_SELECT_SETTING, (key,)).fetchone()
        return None if row is None else row[0]

    def save_setting(self, key: str, value: str) -> None:
        """Store a setting, replacing any earlier value."""
        with self._connection() as connection, _transaction(connection):
            connection.execute(_SAVE_SETTING, (key, value))

    def _to_budget_change(
        self, row: tuple[str | None, str, int | None]
    ) -> BudgetChange:
        category, month_text, cents = row
        try:
            amount = None if cents is None else from_cents(cents)
            return BudgetChange(category, Month.parse(month_text), amount)
        except (ValueError, ValidationError) as exc:
            raise StorageError(
                f"{self._path}: a stored budget change is invalid: {exc}"
            ) from exc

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
        connection = open_database(self._path, create=self._create)
        try:
            yield connection
        except sqlite3.Error as exc:
            raise database_error(self._path, exc) from exc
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


def _matching_row(
    rows: list[tuple[int, str | None]], category: str | None
) -> int | None:
    """Return the id of the row for the same budget, comparing with casefold()."""
    wanted = None if category is None else category.casefold()
    for row_id, stored in rows:
        folded = None if stored is None else stored.casefold()
        if folded == wanted:
            return row_id
    return None
