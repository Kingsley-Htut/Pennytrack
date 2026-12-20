"""The versioned SQLite schema and the migration runner.

Where this fits: the SQLite repository calls open_database() and gets back a
connection whose schema is already up to date. Nothing above this module
knows how the schema is built or upgraded.

Rules (ADR 0006): each migration runs in one explicit transaction that also
raises PRAGMA user_version, so a failed migration changes nothing. An existing
database is backed up before it is upgraded. A database newer than this
program understands is refused untouched. There are no downgrades.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from pennytrack.database_copy import give_up_when_busy
from pennytrack.database_errors import database_error, missing_database
from pennytrack.repository import StorageError

# How long to wait for another program's lock on the database before giving
# up with a "busy" message. This is also sqlite3's own default.
BUSY_TIMEOUT_SECONDS = 5.0


class MigrationError(StorageError):
    """Raised when a database cannot be safely brought up to date."""


class DatabaseTooNewError(MigrationError):
    """Raised when a database was written by a newer version of PennyTrack."""


@dataclass(frozen=True)
class Migration:
    """One numbered schema step.

    Statements are run one by one rather than with executescript(), because
    executescript() commits first and would break the single transaction.
    """

    version: int
    description: str
    statements: tuple[str, ...]


_V1_STATEMENTS = (
    # INTEGER PRIMARY KEY without AUTOINCREMENT gives a new row the highest
    # existing id plus one, which is exactly the 1.0 rule for expense IDs.
    # Amounts are whole cents (ADR 0006); 99999999999 is 999,999,999.99.
    # The CHECKs repeat the application's rules as a last line of defence.
    """
    CREATE TABLE expenses (
        id INTEGER PRIMARY KEY,
        date TEXT NOT NULL
            CHECK (typeof(date) = 'text'
                   AND date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        amount_cents INTEGER NOT NULL
            CHECK (typeof(amount_cents) = 'integer'
                   AND amount_cents > 0
                   AND amount_cents <= 99999999999),
        category TEXT NOT NULL CHECK (length(trim(category)) > 0),
        description TEXT NOT NULL CHECK (length(trim(description)) > 0)
    )
    """,
    "CREATE INDEX idx_expenses_date ON expenses (date)",
    # Custom categories only. The defaults live in code, and a category that
    # is merely used by an expense needs no row (ADR 0008). NOCASE folds only
    # A-Z, so the services must also compare with casefold().
    """
    CREATE TABLE categories (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE
            CHECK (length(trim(name)) > 0)
    )
    """,
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    "INSERT INTO settings (key, value) VALUES ('currency_symbol', '$')",
)

_V2_STATEMENTS = (
    # One row per budget change (FR-16). A NULL category is the overall budget
    # and a NULL amount stops the budget from that month. Earlier months keep
    # their old amounts because a change only ever applies from its own month.
    # Amounts are whole cents with the same limits as expenses.
    """
    CREATE TABLE budget_changes (
        id INTEGER PRIMARY KEY,
        category TEXT
            CHECK (category IS NULL OR length(trim(category)) > 0),
        effective_from TEXT NOT NULL
            CHECK (typeof(effective_from) = 'text'
                   AND effective_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
        amount_cents INTEGER
            CHECK (amount_cents IS NULL
                   OR (typeof(amount_cents) = 'integer'
                       AND amount_cents > 0
                       AND amount_cents <= 99999999999))
    )
    """,
    # At most one change per budget per month. SQLite treats NULLs as
    # distinct, so the overall budget (NULL category) needs its own index.
    # NOCASE folds only A-Z, so the service also compares with casefold().
    """
    CREATE UNIQUE INDEX idx_budget_changes_overall
        ON budget_changes (effective_from)
        WHERE category IS NULL
    """,
    """
    CREATE UNIQUE INDEX idx_budget_changes_category
        ON budget_changes (category COLLATE NOCASE, effective_from)
        WHERE category IS NOT NULL
    """,
)

MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "create expenses, categories and settings", _V1_STATEMENTS),
    Migration(2, "create budget changes", _V2_STATEMENTS),
)


def open_database(
    path: Path | str,
    migrations: Sequence[Migration] = MIGRATIONS,
    *,
    create: bool = True,
) -> sqlite3.Connection:
    """Open the database at path, upgrading it as needed.

    A missing database, and its folder, are created only when ``create`` is
    True. With False, a missing file raises DatabaseMissingError and nothing
    is created, so a database that disappears while PennyTrack runs is
    reported instead of silently replaced by an empty one (ADR 0023).

    Returns a connection in autocommit mode (callers use explicit BEGIN and
    COMMIT) with foreign keys switched on. Raises StorageError (with a plain
    message from database_errors) if the file cannot be opened or read, and
    MigrationError (or DatabaseTooNewError) if it cannot be safely brought up
    to date. In every failure case the database is left exactly as it was
    found.
    """
    _check_sequence(migrations)
    db_path = Path(path)
    if not create and not db_path.is_file():
        raise missing_database(db_path)
    try:
        if create:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            target = str(db_path)
        else:
            # mode=rw opens an existing file and never creates one, even if
            # the file disappears between the check above and this line.
            target = f"file:{quote(str(db_path.absolute()))}?mode=rw"
        connection = sqlite3.connect(
            target,
            isolation_level=None,
            timeout=BUSY_TIMEOUT_SECONDS,
            uri=not create,
        )
    except OSError as exc:
        raise StorageError(f"Cannot open database {db_path}: {exc}") from exc
    except sqlite3.Error as exc:
        raise database_error(db_path, exc) from exc
    try:
        _upgrade(connection, db_path, migrations)
        connection.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error as exc:
        connection.close()
        raise database_error(db_path, exc) from exc
    except BaseException:
        connection.close()
        raise
    return connection


def _check_sequence(migrations: Sequence[Migration]) -> None:
    if not migrations:
        raise ValueError("At least one migration is required.")
    for expected, migration in enumerate(migrations, start=1):
        if migration.version != expected:
            raise ValueError(
                "Migrations must be numbered 1, 2, 3 without gaps; "
                f"found {migration.version} at position {expected}."
            )


def _upgrade(
    connection: sqlite3.Connection, db_path: Path, migrations: Sequence[Migration]
) -> None:
    latest = migrations[-1].version
    current = _read_version(connection, db_path)
    if current > latest:
        raise DatabaseTooNewError(
            f"{db_path} is at schema version {current}, but this PennyTrack "
            f"only understands versions up to {latest}. Update PennyTrack. "
            "The database was not changed."
        )
    if current == latest:
        return
    if current == 0:
        _require_empty(connection, db_path)
    else:
        _backup(connection, db_path, current)
    for migration in migrations:
        if migration.version > current:
            _apply(connection, migration)


def _read_version(connection: sqlite3.Connection, db_path: Path) -> int:
    try:
        row = connection.execute("PRAGMA user_version").fetchone()
    except sqlite3.Error as exc:
        raise database_error(db_path, exc) from exc
    return int(row[0])


def _require_empty(connection: sqlite3.Connection, db_path: Path) -> None:
    """Refuse a database with tables but no version: it is not ours."""
    (count,) = connection.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    if count:
        raise MigrationError(
            f"{db_path} is an SQLite database but not a PennyTrack one: it "
            "has no schema version yet already contains tables. It was not "
            "changed."
        )


def _backup(connection: sqlite3.Connection, db_path: Path, version: int) -> None:
    """Copy the database before upgrading it; never overwrite an old backup."""
    backup_path = _unused_backup_path(db_path, version)
    try:
        target = sqlite3.connect(backup_path)
        try:
            connection.backup(target, progress=give_up_when_busy)
            copied = int(target.execute("PRAGMA user_version").fetchone()[0])
        finally:
            target.close()
        if copied != version:
            raise MigrationError(f"The backup {backup_path} failed its check.")
    except (OSError, sqlite3.Error, MigrationError) as exc:
        backup_path.unlink(missing_ok=True)
        raise MigrationError(
            f"Cannot back up {db_path} before upgrading it: {exc}. "
            "The database was not changed."
        ) from exc


def _unused_backup_path(db_path: Path, version: int) -> Path:
    name = f"{db_path.name}.v{version}.bak"
    candidate = db_path.with_name(name)
    counter = 2
    while candidate.exists():
        candidate = db_path.with_name(f"{name}{counter}")
        counter += 1
    return candidate


def _apply(connection: sqlite3.Connection, migration: Migration) -> None:
    try:
        connection.execute("BEGIN IMMEDIATE")
        for statement in migration.statements:
            connection.execute(statement)
        # PRAGMA cannot take bound parameters. The value is an int from our
        # own code, never user input.
        connection.execute(f"PRAGMA user_version = {int(migration.version)}")
        connection.execute("COMMIT")
    except sqlite3.Error as exc:
        _rollback(connection)
        raise MigrationError(
            f"Migration {migration.version} ({migration.description}) failed: "
            f"{exc}. The database was left at version {migration.version - 1}."
        ) from exc
    except BaseException:
        _rollback(connection)
        raise


def _rollback(connection: sqlite3.Connection) -> None:
    if connection.in_transaction:
        connection.execute("ROLLBACK")
