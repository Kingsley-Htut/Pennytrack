"""Back up the database before an import (ADR 0010).

Backups are named <db name>.pre-import-0001.bak, -0002 and so on. The number
only goes up, so the newest backups are always the ones with the highest
numbers. Old backups are pruned only after an import is saved, and the copy
made for an import that fails is removed again, so a failed import leaves the
folder as it was (issue #46). Only files with exactly this name pattern are
ever pruned; migration backups (.v1.bak, .pre-sqlite.bak) are never touched.
"""

import contextlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from pennytrack.repository import StorageError

KEEP_BACKUPS = 5
_MARKER = ".pre-import-"


@dataclass(frozen=True)
class BackupResult:
    """The backup that was made and the older import backups that were removed."""

    path: Path
    removed: tuple[Path, ...]


def backup_before_import(db_path: Path | str) -> Path | None:
    """Copy the database next to itself under the next backup number.

    Returns the copy, or None when the database file does not exist yet,
    because there is nothing to back up. Raises StorageError if the copy cannot
    be made or checked; in that case no backup file is left behind. Old copies
    are pruned separately, and only after the import is saved (issue #46).
    """
    database = Path(db_path)
    if not database.exists():
        return None
    try:
        existing = _numbered_backups(database)
        number = existing[-1][0] + 1 if existing else 1
        destination = database.with_name(f"{database.name}{_MARKER}{number:04d}.bak")
        _copy_database(database, destination)
    except OSError as exc:
        raise StorageError(f"Cannot back up {database}: {exc}") from exc
    return destination


def prune_import_backups(
    db_path: Path | str, *, keep: int = KEEP_BACKUPS
) -> tuple[Path, ...]:
    """Remove all but the newest ``keep`` import backups; return those removed.

    Called after an import has been saved, so it never raises for a file it
    cannot remove: the import itself already succeeded, and a copy that stays
    is only an extra backup.
    """
    if keep < 1:
        raise ValueError("keep must be at least 1.")
    database = Path(db_path)
    removed = []
    for _, path in _numbered_backups(database)[:-keep]:
        try:
            path.unlink()
        except OSError:
            continue
        removed.append(path)
    return tuple(removed)


def discard_import_backup(backup: Path) -> None:
    """Remove a backup made for an import that was not saved."""
    _remove(backup)


def _numbered_backups(database: Path) -> list[tuple[int, Path]]:
    """Return (number, path) for every import backup of this database."""
    pattern = re.compile(re.escape(f"{database.name}{_MARKER}") + r"([0-9]+)\.bak")
    found = []
    for entry in database.parent.iterdir():
        match = pattern.fullmatch(entry.name)
        if match is not None and entry.is_file():
            found.append((int(match.group(1)), entry))
    return sorted(found)


def _copy_database(source_path: Path, destination: Path) -> None:
    # sqlite3's own backup copies a consistent snapshot, unlike a plain file copy.
    try:
        with (
            contextlib.closing(sqlite3.connect(source_path)) as source,
            contextlib.closing(sqlite3.connect(destination)) as target,
        ):
            source.backup(target)
            original = _user_version(source)
            copied = _user_version(target)
    except sqlite3.Error as exc:
        _remove(destination)
        raise StorageError(f"Cannot back up {source_path}: {exc}") from exc
    if original != copied:
        _remove(destination)
        raise StorageError(f"The backup of {source_path} does not match the original.")


def _user_version(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)
