"""One-time copy of 1.0 JSON data into a SQLite database (ADR 0009).

Where this fits: it sits beside the repositories. It reads the old data through
JsonExpenseRepository and writes it using the schema from migrations.py. The
CLI's migrate-json command is its only caller.

Rules (ADR 0006 and ADR 0009): the JSON file is only ever read, and a copy of
it is kept before anything else happens. The whole copy is one transaction. Every
row is read back and compared before the transaction is committed, so the
database ends up either complete or untouched. A database that already holds
expenses is refused.
"""

import contextlib
import datetime
import shutil
import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pennytrack.migrations import MigrationError, open_database
from pennytrack.models import Expense, format_expense_id, id_number
from pennytrack.money import from_cents, to_cents
from pennytrack.storage import JsonExpenseRepository
from pennytrack.validation import ValidationError

_INSERT = (
    "INSERT INTO expenses (id, date, amount_cents, category, description) "
    "VALUES (?, ?, ?, ?, ?)"
)
_SELECT_ALL = (
    "SELECT id, date, amount_cents, category, description FROM expenses ORDER BY id"
)
_COUNT = "SELECT COUNT(*) FROM expenses"

_Row = tuple[int, str, int, str, str]


@dataclass(frozen=True)
class MigrationReport:
    """What a successful migration did, so the user can check it."""

    json_path: Path
    db_path: Path
    json_backup_path: Path
    expense_count: int
    total: Decimal
    first_id: str | None
    last_id: str | None


def migrate_json_to_sqlite(
    json_path: Path | str, db_path: Path | str
) -> MigrationReport:
    """Copy every expense in a 1.0 JSON file into a new or empty database.

    IDs are kept exactly, including gaps left by deleted expenses, so the next
    new expense still gets "highest + 1". The JSON file is never changed.
    Raises MigrationError (or another StorageError) and leaves the database and
    the JSON file as they were if anything goes wrong.
    """
    source = Path(json_path)
    target = Path(db_path)
    if source.resolve() == target.resolve():
        raise MigrationError("The JSON file and the database must be different files.")

    expenses = _load_source(source)
    rows = _to_rows(expenses)
    backup_path = _backup_json(source)
    database_existed = target.exists()
    try:
        _write_database(target, expenses, rows)
    except BaseException:
        _discard(backup_path)
        if not database_existed:
            _discard(target)
            _discard(target.with_name(f"{target.name}-journal"))
        raise

    return MigrationReport(
        json_path=source,
        db_path=target,
        json_backup_path=backup_path,
        expense_count=len(expenses),
        total=sum((expense.amount for expense in expenses), Decimal(0)),
        first_id=expenses[0].id if expenses else None,
        last_id=expenses[-1].id if expenses else None,
    )


def format_report(report: MigrationReport) -> str:
    """Return the verification report as text for the terminal."""
    if report.first_id is None:
        ids = "none"
    else:
        ids = f"{report.first_id} to {report.last_id}"
    return "\n".join(
        [
            "Migration complete. Your 1.0 JSON file was not changed.",
            "",
            f"  JSON file:    {report.json_path}",
            f"  JSON backup:  {report.json_backup_path}",
            f"  Database:     {report.db_path}",
            f"  Expenses:     {report.expense_count}",
            f"  Total:        {report.total:.2f}",
            f"  IDs:          {ids}",
            "",
            "Verified: every expense was read back from the database and matched",
            "the JSON file (ID, date, amount, category and description) before",
            "the copy was committed.",
        ]
    )


def _load_source(json_path: Path) -> list[Expense]:
    """Read the JSON file strictly and return its expenses ordered by ID."""
    if not json_path.is_file():
        raise MigrationError(
            f"There is no 1.0 data file at {json_path}. Nothing was changed."
        )
    expenses = JsonExpenseRepository(json_path).load()
    ids = [expense.id for expense in expenses]
    if len(ids) != len(set(ids)):
        raise MigrationError(
            f"{json_path} contains duplicate expense IDs. Nothing was changed."
        )
    return sorted(expenses, key=id_number)


def _to_rows(expenses: list[Expense]) -> list[_Row]:
    """Convert expenses to database rows before any file is touched."""
    rows: list[_Row] = []
    for expense in expenses:
        try:
            cents = to_cents(expense.amount)
        except ValidationError as exc:
            raise MigrationError(f"{expense.id}: {exc} Nothing was changed.") from exc
        rows.append(
            (
                id_number(expense),
                expense.date.isoformat(),
                cents,
                expense.category,
                expense.description,
            )
        )
    return rows


def _backup_json(json_path: Path) -> Path:
    """Copy the JSON file next to itself; never overwrite an earlier copy."""
    name = f"{json_path.name}.pre-sqlite.bak"
    candidate = json_path.with_name(name)
    counter = 2
    while candidate.exists():
        candidate = json_path.with_name(f"{name}{counter}")
        counter += 1
    try:
        shutil.copy2(json_path, candidate)
    except OSError as exc:
        raise MigrationError(
            f"Cannot back up {json_path}: {exc}. Nothing was changed."
        ) from exc
    return candidate


def _write_database(db_path: Path, expenses: list[Expense], rows: list[_Row]) -> None:
    """Insert every row in one transaction, verify it, then commit."""
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            (existing,) = connection.execute(_COUNT).fetchone()
            if existing:
                raise MigrationError(
                    f"{db_path} already contains {existing} expense(s), so "
                    "nothing was changed. The migration only runs into a new "
                    "or empty database: choose another --db-file."
                )
            connection.executemany(_INSERT, rows)
            _check_stored(connection, expenses)
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
    except (sqlite3.Error, OverflowError) as exc:
        raise MigrationError(
            f"Cannot write {db_path}: {exc}. Nothing was changed."
        ) from exc
    finally:
        connection.close()


def _check_stored(connection: sqlite3.Connection, expected: list[Expense]) -> None:
    """Read every row back and require it to equal the original expense."""
    try:
        stored = [
            Expense(
                id=format_expense_id(row_id),
                date=datetime.date.fromisoformat(date_text),
                amount=from_cents(cents),
                category=category,
                description=description,
            )
            for row_id, date_text, cents, category, description in connection.execute(
                _SELECT_ALL
            )
        ]
    except (ValueError, ValidationError) as exc:
        raise MigrationError(
            f"Verification failed: {exc}. Nothing was changed."
        ) from exc
    if stored != expected:
        raise MigrationError(
            "Verification failed: the database does not match the JSON file. "
            "Nothing was changed."
        )


def _discard(path: Path) -> None:
    """Delete a file we created, ignoring a failure to do so."""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)
