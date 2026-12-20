"""Copying and checking SQLite database files (ADR 0010, FR-34, FR-35).

Every backup and every restore copies with SQLite's backup API, never as a
plain file copy, because the API copies a consistent snapshot even while the
database is in use. A file that is only to be read, such as a backup chosen
for a restore, is opened read-only, so nothing PennyTrack does can change it.

The import backup (import_backup.py), the backup service
(backup_service.py) and the backup before a schema upgrade (migrations.py)
share these helpers.

Python's ``Connection.backup()`` tries again for ever while another program,
such as a database browser, holds a lock on either database, so a backup
would hang. Every copy passes ``give_up_when_busy`` as its progress function,
which stops it with a "busy" error instead (Step 21).
"""

import contextlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

from pennytrack.database_errors import database_error
from pennytrack.repository import StorageError

SQLITE_HEADER = b"SQLite format 3\x00"


def is_sqlite_file(path: Path) -> bool:
    """Return True when ``path`` is a file that starts like a SQLite database."""
    try:
        with path.open("rb") as handle:
            return handle.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError:
        return False


@contextlib.contextmanager
def open_read_only(path: Path) -> Iterator[sqlite3.Connection]:
    """Open the database at ``path`` read-only; never create or change it."""
    uri = f"file:{quote(str(path.absolute()))}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        yield connection
    finally:
        connection.close()


def is_busy(error: sqlite3.Error) -> bool:
    """True when SQLite reports that another connection holds a lock."""
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in (
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
    )


def give_up_when_busy(status: int, remaining: int, total: int) -> None:
    """Progress function for ``Connection.backup()``: stop a copy that must wait.

    A step that reports busy has already waited for the connection's timeout
    (5 seconds by default), so waiting longer would only hang. Raises
    SQLite's own "database is locked" error, with its result code, which the
    callers report as a busy database.
    """
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = status
        raise error


def user_version(connection: sqlite3.Connection) -> int:
    """Return a database's schema version (PRAGMA user_version)."""
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def copy_database(
    source_path: Path, destination: Path, *, read_only_source: bool = False
) -> None:
    """Copy the database at ``source_path`` to a new file at ``destination``.

    The copy is checked to have the same schema version as the original. On
    any failure the destination is removed and StorageError is raised.
    ``read_only_source`` opens the original read-only, for a file that must
    never change.
    """
    try:
        with contextlib.ExitStack() as stack:
            if read_only_source:
                source = stack.enter_context(open_read_only(source_path))
            else:
                source = stack.enter_context(
                    contextlib.closing(sqlite3.connect(source_path))
                )
            target = stack.enter_context(
                contextlib.closing(sqlite3.connect(destination))
            )
            source.backup(target, progress=give_up_when_busy)
            original = user_version(source)
            copied = user_version(target)
    except (OSError, sqlite3.Error) as exc:
        remove_quietly(destination)
        if isinstance(exc, sqlite3.Error) and is_busy(exc):
            raise database_error(source_path, exc) from exc
        raise StorageError(f"Cannot back up {source_path}: {exc}") from exc
    if not original == copied:
        remove_quietly(destination)
        raise StorageError(f"The backup of {source_path} does not match the original.")


def remove_quietly(path: Path) -> None:
    """Remove ``path`` if it exists, ignoring errors: it is only a leftover."""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)
