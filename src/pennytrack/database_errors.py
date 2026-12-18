"""Plain-language messages for problems with the SQLite database (ADR 0023).

SQLite's own messages, such as "database disk image is malformed", say neither
what happened nor what to do. The errors here do both, and keep SQLite's words
in brackets for anyone looking into the problem. All of them are
StorageError, so the menu, the pages and the API already report them.
"""

import sqlite3
from pathlib import Path

from pennytrack.repository import StorageError


class DatabaseBusyError(StorageError):
    """Another program holds a lock on the database for too long."""


class DatabaseDamagedError(StorageError):
    """The database file is not a readable SQLite database any more."""


class DatabaseReadOnlyError(StorageError):
    """The database, or its folder, cannot be written to."""


class DatabaseMissingError(StorageError):
    """The database file disappeared after PennyTrack started using it."""


def missing_database(db_path: Path) -> DatabaseMissingError:
    """Return the error for a database that is no longer where it was."""
    return DatabaseMissingError(
        f"The database {db_path} is missing. It may have been moved, renamed or "
        "deleted, or its folder may be gone. PennyTrack has not made a new, "
        "empty database in its place. Put the file back, or stop PennyTrack "
        "and start it again to begin a new database."
    )


def damaged_database(db_path: Path, detail: str) -> DatabaseDamagedError:
    """Return the error for a damaged database file."""
    return DatabaseDamagedError(
        f"The database {db_path} is damaged and cannot be used. PennyTrack has "
        "not changed it. If you have a backup copy, put it in its place. "
        f"(SQLite: {detail})"
    )


def database_error(db_path: Path, error: sqlite3.Error) -> StorageError:
    """Turn an error from Python's sqlite3 module into a plain message."""
    # The low byte is SQLite's primary result code; the rest adds detail.
    code = getattr(error, "sqlite_errorcode", None)
    primary = None if code is None else code & 0xFF
    detail = f"(SQLite: {error})"
    if primary in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return DatabaseBusyError(
            f"The database {db_path} is busy: another program is using it. Wait "
            "a moment and try again. If this keeps happening, close the other "
            f"programs that use this file. {detail}"
        )
    if primary in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
        return damaged_database(db_path, str(error))
    if primary == sqlite3.SQLITE_READONLY:
        return DatabaseReadOnlyError(
            f"PennyTrack cannot save changes: the database {db_path} or its "
            f"folder is read-only. Nothing was saved. {detail}"
        )
    if primary == sqlite3.SQLITE_FULL:
        return StorageError(
            f"The disk is full, so nothing was saved to {db_path}. Free some "
            f"space and try again. {detail}"
        )
    if primary == sqlite3.SQLITE_CANTOPEN:
        return StorageError(
            f"PennyTrack cannot open the database {db_path}. Check that the file "
            f"and its folder exist and that you can use them. {detail}"
        )
    if primary == sqlite3.SQLITE_IOERR:
        return StorageError(
            f"Your computer could not read or write the database {db_path}. If "
            f"it is on a removable or network drive, check the drive. {detail}"
        )
    return StorageError(f"Cannot use the database {db_path}. {detail}")
