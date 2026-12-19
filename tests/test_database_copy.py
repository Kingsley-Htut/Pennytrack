"""Tests for the shared SQLite copy helpers (database_copy.py).

The import backup and the backup service both copy with these, so the 2.0
import backup tests (tests/test_import_backup.py) cover them too.
"""

import sqlite3
from pathlib import Path

import pytest
from helpers import seed, stored

from pennytrack.database_copy import (
    copy_database,
    is_sqlite_file,
    open_read_only,
    remove_quietly,
    user_version,
)
from pennytrack.repository import StorageError

ROWS = [("2026-12-01", "12.50", "Food", "Lunch")]


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "pennytrack.db"
    seed(path, ROWS)
    return path


def test_a_sqlite_file_is_recognised_by_its_header(
    database: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other.txt"
    other.write_text("SQLite format 2")
    assert is_sqlite_file(database)
    assert not is_sqlite_file(other)
    assert not is_sqlite_file(tmp_path / "missing.db")
    assert not is_sqlite_file(tmp_path)


def test_read_only_never_creates_a_file(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.OperationalError), open_read_only(tmp_path / "x.db"):
        pass
    assert not (tmp_path / "x.db").exists()


def test_read_only_refuses_to_write(database: Path) -> None:
    with open_read_only(database) as connection:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM expenses")
    assert len(stored(database)) == 1


def test_a_copy_has_the_same_data_and_version(database: Path, tmp_path: Path) -> None:
    copy = tmp_path / "copy.db"
    copy_database(database, copy)
    assert stored(copy) == stored(database)
    with open_read_only(copy) as connection:
        assert user_version(connection) == 2


def test_a_read_only_source_can_be_copied(database: Path, tmp_path: Path) -> None:
    database.chmod(0o444)
    try:
        copy_database(database, tmp_path / "copy.db", read_only_source=True)
    finally:
        database.chmod(0o644)
    assert stored(tmp_path / "copy.db") == stored(database)


def test_a_failed_copy_leaves_no_file(tmp_path: Path) -> None:
    source = tmp_path / "not-a-database.db"
    source.write_text("plain text")
    destination = tmp_path / "copy.db"
    with pytest.raises(StorageError, match="Cannot back up"):
        copy_database(source, destination)
    assert not destination.exists()


def test_removing_quietly_ignores_missing_files(tmp_path: Path) -> None:
    remove_quietly(tmp_path / "missing")
    (tmp_path / "present").write_text("x")
    remove_quietly(tmp_path / "present")
    assert not (tmp_path / "present").exists()
