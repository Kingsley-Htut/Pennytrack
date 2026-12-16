"""Tests for the versioned SQLite schema and the migration runner."""

import contextlib
import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from pennytrack.migrations import (
    MIGRATIONS,
    DatabaseTooNewError,
    Migration,
    MigrationError,
    open_database,
)
from pennytrack.repository import StorageError

LATEST = MIGRATIONS[-1].version
NEXT = LATEST + 1
ADD_NOTES = Migration(
    NEXT, "add notes", ("ALTER TABLE expenses ADD COLUMN notes TEXT",)
)
BROKEN = Migration(
    NEXT,
    "broken",
    (
        "CREATE TABLE half_done (x INTEGER)",
        "INSERT INTO missing_table VALUES (1)",
    ),
)
INSERT_EXPENSE = (
    "INSERT INTO expenses (date, amount_cents, category, description) "
    "VALUES (?, ?, ?, ?)"
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "expenses.db"


@pytest.fixture
def conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_database(db_path)
    yield connection
    connection.close()


def query(path: Path, sql: str) -> list[tuple[object, ...]]:
    """Read from a database with a plain connection, bypassing the runner."""
    with contextlib.closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql).fetchall()


def raw_version(path: Path) -> int:
    return int(query(path, "PRAGMA user_version")[0][0])


def table_names(path: Path) -> list[str]:
    rows = query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")
    return sorted(str(row[0]) for row in rows)


def open_and_close(path: Path, migrations: Sequence[Migration] = MIGRATIONS) -> None:
    open_database(path, migrations).close()


def add_expense(connection: sqlite3.Connection, amount_cents: int = 1210) -> None:
    connection.execute(INSERT_EXPENSE, ("2026-12-10", amount_cents, "Food", "Lunch"))


# --- Creating a new database ---


def test_new_database_has_latest_version_and_tables(db_path: Path) -> None:
    open_and_close(db_path)
    assert raw_version(db_path) == LATEST
    assert table_names(db_path) == [
        "budget_changes",
        "categories",
        "expenses",
        "settings",
    ]


def test_new_database_has_the_default_currency_symbol(db_path: Path) -> None:
    open_and_close(db_path)
    assert query(db_path, "SELECT key, value FROM settings") == [
        ("currency_symbol", "$")
    ]


def test_missing_folders_are_created(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "expenses.db"
    open_and_close(path)
    assert raw_version(path) == LATEST


def test_connection_uses_autocommit_and_foreign_keys(
    conn: sqlite3.Connection,
) -> None:
    assert conn.isolation_level is None
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_new_database_makes_no_backup(db_path: Path, tmp_path: Path) -> None:
    open_and_close(db_path)
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.db"]


def test_reopening_a_current_database_changes_nothing(
    db_path: Path, tmp_path: Path
) -> None:
    first = open_database(db_path)
    add_expense(first)
    first.close()
    before = db_path.read_bytes()
    open_and_close(db_path)
    assert db_path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.db"]


# --- Upgrading ---


def test_upgrade_keeps_data_and_raises_the_version(db_path: Path) -> None:
    first = open_database(db_path)
    add_expense(first)
    first.close()
    open_and_close(db_path, (*MIGRATIONS, ADD_NOTES))
    assert raw_version(db_path) == NEXT
    assert query(db_path, "SELECT amount_cents, notes FROM expenses") == [(1210, None)]


def test_upgrade_backs_up_the_old_database_first(db_path: Path, tmp_path: Path) -> None:
    first = open_database(db_path)
    add_expense(first)
    first.close()
    open_and_close(db_path, (*MIGRATIONS, ADD_NOTES))
    backup = tmp_path / f"expenses.db.v{LATEST}.bak"
    assert raw_version(backup) == LATEST
    assert query(backup, "SELECT COUNT(*) FROM expenses") == [(1,)]


def test_an_existing_backup_is_never_overwritten(db_path: Path, tmp_path: Path) -> None:
    open_and_close(db_path)
    taken = tmp_path / f"expenses.db.v{LATEST}.bak"
    taken.write_bytes(b"precious")
    open_and_close(db_path, (*MIGRATIONS, ADD_NOTES))
    assert taken.read_bytes() == b"precious"
    assert raw_version(tmp_path / f"expenses.db.v{LATEST}.bak2") == LATEST


def test_migrations_already_applied_are_skipped(db_path: Path, tmp_path: Path) -> None:
    open_and_close(db_path)
    open_and_close(db_path, (*MIGRATIONS, ADD_NOTES))
    open_and_close(db_path, (*MIGRATIONS, ADD_NOTES))
    assert raw_version(db_path) == NEXT
    assert len(list(tmp_path.glob("expenses.db.v*.bak*"))) == 1


# --- Failures leave everything as it was ---


def test_failed_upgrade_leaves_data_and_version_unchanged(
    db_path: Path, tmp_path: Path
) -> None:
    first = open_database(db_path)
    add_expense(first)
    first.close()
    with pytest.raises(MigrationError, match="failed"):
        open_database(db_path, (*MIGRATIONS, BROKEN))
    assert raw_version(db_path) == LATEST
    assert "half_done" not in table_names(db_path)
    assert query(db_path, "SELECT amount_cents FROM expenses") == [(1210,)]
    assert (tmp_path / f"expenses.db.v{LATEST}.bak").exists()


def test_failed_first_migration_leaves_an_empty_database(db_path: Path) -> None:
    broken_first = Migration(1, "broken", BROKEN.statements)
    with pytest.raises(MigrationError, match="failed"):
        open_database(db_path, (broken_first,))
    assert raw_version(db_path) == 0
    assert table_names(db_path) == []


def test_newer_database_is_refused_and_untouched(db_path: Path, tmp_path: Path) -> None:
    with contextlib.closing(sqlite3.connect(db_path)) as connection:
        connection.execute("PRAGMA user_version = 99")
    before = db_path.read_bytes()
    with pytest.raises(DatabaseTooNewError, match="99"):
        open_database(db_path)
    assert db_path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.db"]


def test_unrelated_sqlite_database_is_refused_and_untouched(db_path: Path) -> None:
    with contextlib.closing(sqlite3.connect(db_path)) as connection:
        connection.execute("CREATE TABLE notes (x)")
    before = db_path.read_bytes()
    with pytest.raises(MigrationError, match="not a PennyTrack"):
        open_database(db_path)
    assert db_path.read_bytes() == before
    assert raw_version(db_path) == 0


def test_a_file_that_is_not_a_database_is_refused_and_untouched(
    db_path: Path,
) -> None:
    db_path.write_bytes(b"not sqlite " * 200)
    before = db_path.read_bytes()
    with pytest.raises(StorageError):
        open_database(db_path)
    assert db_path.read_bytes() == before


@pytest.mark.parametrize(
    "migrations",
    [
        (),
        (Migration(2, "starts at two", ("SELECT 1",)),),
        (MIGRATIONS[0], Migration(3, "skips two", ("SELECT 1",))),
    ],
)
def test_badly_numbered_migrations_are_rejected_before_opening(
    db_path: Path, migrations: tuple[Migration, ...]
) -> None:
    with pytest.raises(ValueError):
        open_database(db_path, migrations)
    assert not db_path.exists()


# --- The schema's own safety checks ---


@pytest.mark.parametrize(
    "values",
    [
        ("2026-12-10", 0, "Food", "Lunch"),
        ("2026-12-10", -1, "Food", "Lunch"),
        ("2026-12-10", 100_000_000_000, "Food", "Lunch"),
        ("2026-12-10", 1.5, "Food", "Lunch"),
        ("2026-12-10", 100, "", "Lunch"),
        ("2026-12-10", 100, "   ", "Lunch"),
        ("2026-12-10", 100, "Food", ""),
        ("10/12/2026", 100, "Food", "Lunch"),
        ("2026-12-1", 100, "Food", "Lunch"),
    ],
)
def test_database_rejects_invalid_expense_rows(
    conn: sqlite3.Connection, values: tuple[object, ...]
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(INSERT_EXPENSE, values)
    assert conn.execute("SELECT COUNT(*) FROM expenses").fetchone() == (0,)


@pytest.mark.parametrize("amount_cents", [1, 99_999_999_999])
def test_database_accepts_the_boundary_amounts(
    conn: sqlite3.Connection, amount_cents: int
) -> None:
    add_expense(conn, amount_cents)
    assert conn.execute("SELECT amount_cents FROM expenses").fetchall() == [
        (amount_cents,)
    ]


def test_new_ids_are_highest_plus_one_like_1_0(conn: sqlite3.Connection) -> None:
    def ids() -> list[int]:
        return [row[0] for row in conn.execute("SELECT id FROM expenses ORDER BY id")]

    for _ in range(3):
        add_expense(conn)
    conn.execute("DELETE FROM expenses WHERE id = 2")
    add_expense(conn)
    assert ids() == [1, 3, 4]
    conn.execute("DELETE FROM expenses WHERE id = 4")
    add_expense(conn)
    assert ids() == [1, 3, 4]


def test_category_names_are_unique_ignoring_case(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO categories (name) VALUES (?)", ("Pets",))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO categories (name) VALUES (?)", ("pets",))


@pytest.mark.parametrize("name", ["", "   "])
def test_category_names_cannot_be_empty(conn: sqlite3.Connection, name: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))


def test_setting_keys_are_unique(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)", ("currency_symbol", "£")
        )
