"""A damaged, busy, read-only or vanished database (ADR 0023, issue #44).

Every case uses a real SQLite file in a temporary folder: damaged on disk,
locked by a second connection, made read-only, or deleted. The checks are
that PennyTrack says what happened in plain words, changes nothing, and never
replaces a missing database with an empty one once it has started.
"""

import hashlib
import io
import os
import sqlite3
import time
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask import Flask
from helpers import build_app, seed, stored, text

from pennytrack import migrations
from pennytrack.cli import main
from pennytrack.database_errors import (
    DatabaseBusyError,
    DatabaseDamagedError,
    DatabaseMissingError,
    DatabaseReadOnlyError,
    database_error,
)
from pennytrack.models import NewExpense
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import server as web_server

ROWS = [
    (f"2026-12-{day:02d}", f"{day}.50", "Food", f"Lunch {day}") for day in range(1, 29)
]
AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
NOT_AS_ROOT = pytest.mark.skipif(AS_ROOT, reason="root can write read-only files")


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "pennytrack.db"
    seed(path, ROWS)
    return path


@pytest.fixture
def quick_lock_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wait a tenth of a second for a lock instead of five, to keep tests fast."""
    monkeypatch.setattr(migrations, "BUSY_TIMEOUT_SECONDS", 0.1)


@pytest.fixture
def locked(database: Path, quick_lock_wait: None) -> Iterator[Path]:
    """The database while another program holds an exclusive lock on it."""
    other = sqlite3.connect(database, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    yield database
    other.execute("ROLLBACK")
    other.close()


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def overwrite_page(path: Path, page: int) -> None:
    """Fill one page of an SQLite file with rubbish, as a disk fault might."""
    page_size = 4096
    data = bytearray(path.read_bytes())
    data[(page - 1) * page_size : page * page_size] = b"\xa5" * page_size
    path.write_bytes(bytes(data))


def index_page(path: Path) -> int:
    """Return the first page of the date index, which reading expenses skips."""
    with sqlite3.connect(path) as connection:
        (page,) = connection.execute(
            "SELECT rootpage FROM sqlite_master WHERE name = 'idx_expenses_date'"
        ).fetchone()
    connection.close()
    return page


def new_lunch() -> NewExpense:
    return NewExpense(
        date=date(2026, 12, 30),
        amount=Decimal("9.90"),
        category="Food",
        description="Late lunch",
    )


# --- Damage ---


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda p: p.write_bytes(p.read_bytes()[:5000]), id="cut short"),
        pytest.param(lambda p: overwrite_page(p, 1), id="first page"),
        pytest.param(lambda p: overwrite_page(p, index_page(p)), id="index page"),
        pytest.param(lambda p: p.write_bytes(b"\x00" * 8192), id="all zeros"),
    ],
)
def test_the_check_finds_damage_and_changes_nothing(database: Path, damage) -> None:
    damage(database)
    before = fingerprint(database)
    with pytest.raises(DatabaseDamagedError) as error:
        SqliteExpenseRepository(database).check()
    assert str(error.value).startswith(f"The database {database} is damaged")
    assert "PennyTrack has not changed it" in str(error.value)
    assert fingerprint(database) == before


def test_damage_that_reading_expenses_misses_is_still_found(database: Path) -> None:
    overwrite_page(database, index_page(database))
    assert len(stored(database)) == len(ROWS)
    with pytest.raises(DatabaseDamagedError):
        SqliteExpenseRepository(database).check()


def test_a_healthy_database_passes_the_check(database: Path) -> None:
    before = fingerprint(database)
    SqliteExpenseRepository(database).check()
    assert fingerprint(database) == before


def test_the_menu_refuses_a_damaged_database_before_it_starts(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    overwrite_page(database, index_page(database))
    assert main(["--data-file", str(database)]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith(f"Error: The database {database} is damaged")
    assert "Menu" not in captured.out


def test_serve_refuses_a_damaged_database_before_it_starts(
    database: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    overwrite_page(database, index_page(database))
    opened: list[object] = []
    monkeypatch.setattr(web_server, "open_server", lambda *args: opened.append(1))
    assert main(["serve", "--db-file", str(database)]) == 1
    assert "is damaged" in capsys.readouterr().err
    assert opened == []


def test_a_page_reports_a_damaged_database(database: Path) -> None:
    overwrite_page(database, 1)
    response = build_app(database).test_client().get("/expenses")
    assert response.status_code == 503
    assert "is damaged and cannot be used" in text(response)


# --- Locked by another program ---


def test_reading_a_locked_database_says_it_is_busy(locked: Path) -> None:
    started = time.monotonic()
    with pytest.raises(DatabaseBusyError) as error:
        SqliteExpenseRepository(locked).list_all()
    # It waited the tenth of a second set by quick_lock_wait, not five seconds.
    assert time.monotonic() - started < 2
    message = str(error.value)
    assert message.startswith(f"The database {locked} is busy")
    assert "Wait a moment and try again" in message
    assert message.endswith("(SQLite: database is locked)")


def test_saving_to_a_locked_database_saves_nothing(
    database: Path, locked: Path
) -> None:
    with pytest.raises(DatabaseBusyError):
        SqliteExpenseRepository(locked).add(new_lunch())


def test_a_page_and_the_api_report_a_busy_database(locked: Path) -> None:
    client = build_app(locked).test_client()
    page = client.get("/expenses")
    api = client.get("/api/expenses")
    assert page.status_code == api.status_code == 503
    assert "is busy: another program is using it" in text(page)
    assert api.get_json()["error"]["title"] == "Database unavailable"


def test_the_lock_wait_is_five_seconds() -> None:
    assert migrations.BUSY_TIMEOUT_SECONDS == 5.0


def test_the_wait_ends_when_the_other_program_lets_go(
    database: Path, quick_lock_wait: None
) -> None:
    other = sqlite3.connect(database, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    other.execute("ROLLBACK")
    other.close()
    assert len(SqliteExpenseRepository(database).list_all()) == len(ROWS)


# --- Read-only ---


@NOT_AS_ROOT
def test_a_read_only_database_can_be_read_but_saves_nothing(database: Path) -> None:
    database.chmod(0o444)
    try:
        repository = SqliteExpenseRepository(database)
        assert len(repository.list_all()) == len(ROWS)
        with pytest.raises(DatabaseReadOnlyError) as error:
            repository.add(new_lunch())
    finally:
        database.chmod(0o644)
    assert str(error.value).startswith("PennyTrack cannot save changes")
    assert "is read-only. Nothing was saved." in str(error.value)
    assert len(stored(database)) == len(ROWS)


@NOT_AS_ROOT
def test_a_page_reports_a_read_only_database(database: Path) -> None:
    database.chmod(0o444)
    try:
        client = build_app(database, WTF_CSRF_ENABLED=False).test_client()
        response = client.post("/categories", data={"name": "Hobbies"})
    finally:
        database.chmod(0o644)
    assert response.status_code == 503
    assert "is read-only. Nothing was saved." in text(response)


# --- A database that disappears after the start ---


def test_a_missing_database_is_reported_and_not_created(tmp_path: Path) -> None:
    path = tmp_path / "gone" / "pennytrack.db"
    with pytest.raises(DatabaseMissingError) as error:
        SqliteExpenseRepository(path, create=False).list_all()
    assert str(error.value).startswith(f"The database {path} is missing.")
    assert "has not made a new, empty database" in str(error.value)
    assert not path.parent.exists()


@pytest.mark.parametrize("what", ["file", "folder"])
def test_a_database_that_disappears_is_not_replaced(database: Path, what: str) -> None:
    repository = SqliteExpenseRepository(database, create=False)
    assert len(repository.list_all()) == len(ROWS)
    database.unlink()
    if what == "folder":
        database.parent.rmdir()
    with pytest.raises(DatabaseMissingError):
        repository.add(new_lunch())
    assert not database.exists()
    assert database.parent.exists() == (what == "file")


def test_by_default_a_missing_database_is_still_created(tmp_path: Path) -> None:
    path = tmp_path / "new" / "pennytrack.db"
    assert SqliteExpenseRepository(path).list_all() == []
    assert path.exists()


def web_app_after_start(database: Path) -> Flask:
    """The web app as "pennytrack serve" builds it."""
    return build_app(database, CREATE_MISSING_DATABASE=False)


def test_the_web_app_reports_a_database_deleted_while_it_runs(database: Path) -> None:
    client = web_app_after_start(database).test_client()
    assert client.get("/expenses").status_code == 200
    database.unlink()
    page = client.get("/expenses")
    api = client.get("/api/expenses")
    assert page.status_code == api.status_code == 503
    assert "is missing" in text(page)
    assert "is missing" in api.get_json()["error"]["message"]
    assert not database.exists()


def test_serve_tells_the_web_app_not_to_create_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apps: list[Flask] = []

    class Server:
        effective_port = 8765

        def run(self) -> None:
            pass

        def close(self) -> None:
            pass

    def fake_open(app: Flask, port: int) -> Server:
        apps.append(app)
        return Server()

    monkeypatch.setattr(web_server, "open_server", fake_open)
    database = tmp_path / "new.db"
    assert main(["serve", "--db-file", str(database)]) == 0
    assert database.exists()
    assert apps[0].config["CREATE_MISSING_DATABASE"] is False


def test_the_menu_reports_a_database_deleted_during_a_session(
    database: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Keyboard(io.StringIO):
        """Types 2 (view all), then deletes the database, then 2 and 9 again."""

        answers = 0

        def readline(self, size: int | None = -1) -> str:
            self.answers += 1
            if self.answers == 2:
                database.unlink()
            return super().readline()

    monkeypatch.setattr("sys.stdin", Keyboard("2\n2\n9\n"))
    assert main(["--data-file", str(database)]) == 0
    out = capsys.readouterr().out
    assert "28 expenses." in out
    assert f"Error: The database {database} is missing." in out
    assert out.rstrip().endswith("Goodbye.")
    assert not database.exists()


# --- Messages for the rarer problems ---


@pytest.mark.parametrize(
    ("code", "kind", "start"),
    [
        (sqlite3.SQLITE_LOCKED, DatabaseBusyError, "The database"),
        (sqlite3.SQLITE_NOTADB, DatabaseDamagedError, "The database"),
        (sqlite3.SQLITE_FULL, StorageError, "The disk is full"),
        (sqlite3.SQLITE_CANTOPEN, StorageError, "PennyTrack cannot open"),
        (sqlite3.SQLITE_IOERR | (1 << 8), StorageError, "Your computer could not"),
        (sqlite3.SQLITE_ERROR, StorageError, "Cannot use the database"),
    ],
)
def test_each_kind_of_sqlite_error_gets_a_plain_message(
    tmp_path: Path, code: int, kind: type[StorageError], start: str
) -> None:
    error = sqlite3.OperationalError("what SQLite said")
    error.sqlite_errorcode = code
    message = database_error(tmp_path / "x.db", error)
    assert type(message) is kind
    assert str(message).startswith(start)
    assert str(message).endswith("what SQLite said)")


def test_an_error_without_a_code_still_gets_a_message(tmp_path: Path) -> None:
    message = database_error(tmp_path / "x.db", sqlite3.Error("odd"))
    assert str(message) == f"Cannot use the database {tmp_path / 'x.db'}. (SQLite: odd)"
