"""Backups and restore for the Mac app (FR-34, FR-35, requirements-v3 section 5).

Where this fits: the app's startup makes the automatic backup, and the
backups page (Step 17) makes manual backups, lists them and restores one.
They all call ``BackupService``. The caller holds the database's lock
(lock.py) the whole time, so no other PennyTrack has the database open.

The kinds:

- automatic: made at launch, at most once per local day, newest 10 kept
- manual: "Back up now", never deleted automatically
- safety: made before every restore, newest 10 kept
- import: made before a CSV import, next to the database (import_backup.py,
  2.0), only listed here

Automatic, manual and safety backups live in ~/.pennytrack/backups/, named
``pennytrack-<kind>-<YYYYMMDD-HHMMSS±HHMM>.db`` in local time with its offset
from UTC, so the order is right even when daylight saving time ends.

Every backup is written under a temporary ``.partial`` name with SQLite's
backup API, checked, and only then given its real name. A backup that fails
is removed and never counts towards the number kept. Pruning removes only
older backups of the same kind, after a new one has been checked.
"""

import datetime
import hashlib
import os
import re
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

from pennytrack.database_copy import (
    copy_database,
    give_up_when_busy,
    is_busy,
    is_sqlite_file,
    open_read_only,
    remove_quietly,
    user_version,
)
from pennytrack.database_errors import database_error
from pennytrack.import_backup import numbered_import_backups
from pennytrack.migrations import MIGRATIONS
from pennytrack.money import from_cents
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository

PARTIAL_SUFFIX = ".partial"
# Files SQLite keeps beside a database while it writes. One left behind by a
# crash belongs to the old database, so a restore moves it aside.
_SIDE_FILES = ("-journal", "-wal", "-shm")
_TIME_FORMAT = "%Y%m%d-%H%M%S%z"
_NAME = re.compile(
    r"pennytrack-(automatic|manual|safety)-"
    r"([0-9]{8}-[0-9]{6}[+-][0-9]{4})(?:-([0-9]+))?\.db"
)
# The tables each schema version has. A test checks that every migration in
# migrations.py is listed, so a new migration cannot be forgotten here.
TABLES_BY_VERSION: dict[int, frozenset[str]] = {
    1: frozenset({"expenses", "categories", "settings"}),
    2: frozenset({"expenses", "categories", "settings", "budget_changes"}),
}
LATEST_VERSION = MIGRATIONS[-1].version


class BackupKind(StrEnum):
    """The four kinds of backup, by when they are made."""

    AUTOMATIC = "automatic"
    MANUAL = "manual"
    SAFETY = "safety"
    IMPORT = "import"


# How many of each kind are kept. Manual backups are never pruned, and import
# backups are pruned by import_backup.py.
KEEP: dict[BackupKind, int] = {BackupKind.AUTOMATIC: 10, BackupKind.SAFETY: 10}


class BackupError(StorageError):
    """A backup could not be made. Nothing was left behind."""


class RestoreRefusedError(StorageError):
    """A restore was refused before anything changed. The message says why."""


@dataclass(frozen=True)
class Backup:
    """One backup file, of any kind."""

    path: Path
    kind: BackupKind
    made: datetime.datetime
    size: int


@dataclass(frozen=True)
class DatabaseSummary:
    """What a checked database holds."""

    path: Path
    schema_version: int
    expense_count: int
    total: Decimal


@dataclass(frozen=True)
class RestoreResult:
    """What a restore did."""

    restored_from: DatabaseSummary
    safety_backup: Backup | None
    now: DatabaseSummary


def local_now() -> datetime.datetime:
    """Return the current local time with its offset from UTC."""
    return datetime.datetime.now().astimezone()


def check_backup(path: Path) -> DatabaseSummary:
    """Check that ``path`` is a usable PennyTrack database, without changing it.

    It must be a SQLite file that passes ``PRAGMA integrity_check``, with a
    schema version from 1 to the newest this app knows, and the tables of
    that version. Raises RestoreRefusedError with the reason otherwise.
    """
    if not path.is_file():
        raise RestoreRefusedError(f"{path} is not a file.")
    if not is_sqlite_file(path):
        raise RestoreRefusedError(
            f"{path} is not a PennyTrack backup: it is not a SQLite database."
        )
    try:
        with open_read_only(path) as connection:
            if not _integrity_ok(connection):
                raise RestoreRefusedError(
                    f"{path} is damaged: it failed SQLite's integrity check."
                )
            version = user_version(connection)
            if version > LATEST_VERSION:
                raise RestoreRefusedError(
                    f"{path} was made by a newer version of PennyTrack (schema "
                    f"version {version}; this version reads up to "
                    f"{LATEST_VERSION}). Update PennyTrack first."
                )
            if version < 1:
                raise RestoreRefusedError(
                    f"{path} is not a PennyTrack backup: it has no PennyTrack tables."
                )
            missing = TABLES_BY_VERSION[version] - _tables(connection)
            if missing:
                raise RestoreRefusedError(
                    f"{path} is not a complete PennyTrack backup: it has no "
                    f"{', '.join(sorted(missing))} table."
                )
            count, cents = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount_cents), 0) FROM expenses"
            ).fetchone()
    except sqlite3.Error as exc:
        raise RestoreRefusedError(f"{path} cannot be read: {exc}.") from exc
    return DatabaseSummary(path, version, int(count), from_cents(int(cents)))


class BackupService:
    """Make, list, prune and restore backups of one database.

    ``database`` is the database file and ``backups_folder`` the folder for
    automatic, manual and safety backups. ``clock`` returns the current local
    time with its offset; tests pass a fixed one.
    """

    def __init__(
        self,
        database: Path,
        backups_folder: Path,
        clock: Callable[[], datetime.datetime] = local_now,
    ) -> None:
        self.database = database
        self.backups_folder = backups_folder
        self._clock = clock

    # --- Making backups ---

    def back_up(self, kind: BackupKind) -> Backup:
        """Make and check a backup of ``kind``, then prune older ones of that kind.

        Raises BackupError if the database is missing or the backup cannot be
        made or checked; nothing is left behind then.
        """
        if kind is BackupKind.IMPORT:
            raise ValueError("Import backups are made by import_backup.py.")
        if not self.database.is_file():
            raise BackupError(f"There is no database at {self.database} to back up.")
        made = self._clock()
        final = self._unused_name(kind, made)
        partial = final.with_name(final.name + PARTIAL_SUFFIX)
        try:
            self.backups_folder.mkdir(parents=True, exist_ok=True)
            copy_database(self.database, partial)
            _require_same_expense_count(self.database, partial)
            os.replace(partial, final)
        except (OSError, StorageError) as exc:
            remove_quietly(partial)
            raise BackupError(
                f"PennyTrack could not back up {self.database}: {_reason(exc)}"
            ) from exc
        self.prune(kind)
        return Backup(final, kind, made, final.stat().st_size)

    def automatic_backup_due(self) -> bool:
        """True when a database exists and no automatic backup was made today.

        "Today" is the local date of the clock. A backup made "after today",
        after the clock was set back, counts as made today.
        """
        if not self.database.is_file():
            return False
        today = self._clock().date()
        automatic = self.list_backups(BackupKind.AUTOMATIC)
        return not automatic or self._local_date(automatic[0].made) < today

    def back_up_if_due(self) -> Backup | None:
        """Make the automatic backup if one is due; return it, or None."""
        if not self.automatic_backup_due():
            return None
        return self.back_up(BackupKind.AUTOMATIC)

    def prune(self, kind: BackupKind) -> tuple[Path, ...]:
        """Remove all but the newest backups of ``kind``; return those removed.

        Manual and import backups are never pruned here. A file that cannot be
        removed stays: it is only an extra backup.
        """
        keep = KEEP.get(kind)
        if keep is None:
            return ()
        removed = []
        for backup in self.list_backups(kind)[keep:]:
            try:
                backup.path.unlink()
            except OSError:
                continue
            removed.append(backup.path)
        return tuple(removed)

    # --- Listing ---

    def list_backups(self, kind: BackupKind | None = None) -> list[Backup]:
        """Return the backups of ``kind`` (or of every kind), newest first.

        Import backups have no time in their names, so their time is when the
        file was last changed. Unfinished ``.partial`` files are not listed.
        """
        found = self._named_backups() + self._import_backups()
        if kind is not None:
            found = [backup for backup in found if backup.kind is kind]
        return sorted(found, key=_newest_first)

    def _named_backups(self) -> list[Backup]:
        if not self.backups_folder.is_dir():
            return []
        found = []
        for entry in self.backups_folder.iterdir():
            match = _NAME.fullmatch(entry.name)
            if match is None or not entry.is_file():
                continue
            made = datetime.datetime.strptime(match.group(2), _TIME_FORMAT)
            found.append(
                Backup(entry, BackupKind(match.group(1)), made, entry.stat().st_size)
            )
        return found

    def _import_backups(self) -> list[Backup]:
        if not self.database.parent.is_dir():
            return []
        found = []
        for _, path in numbered_import_backups(self.database):
            stat = path.stat()
            made = datetime.datetime.fromtimestamp(stat.st_mtime).astimezone()
            found.append(Backup(path, BackupKind.IMPORT, made, stat.st_size))
        return found

    # --- Restoring ---

    def restore(self, backup: Path) -> RestoreResult:
        """Replace the database with ``backup``, after a checked safety backup.

        Nothing changes unless the backup passes ``check_backup()`` and a safety
        backup of the current database (if there is one) has been made and
        checked. The copy itself never leaves a half-written database:
        SQLite's backup API writes the whole backup into the database in one
        transaction, which its journal rolls back if it is cut off. A
        database too damaged for SQLite to open is kept as an exact copy and
        replaced by a checked file that is renamed over it. An older schema
        is then upgraded by the usual migrations, with their own backup.
        """
        restored_from = check_backup(backup)
        if self.database.exists() and self.database.samefile(backup):
            raise RestoreRefusedError(
                "That file is the database PennyTrack is using now. Choose a "
                "backup instead."
            )
        readable = self.database.is_file() and _readable(self.database)
        safety = self._safety_backup(readable)
        try:
            if readable:
                self._copy_into_database(backup)
            else:
                self._replace_database(backup, safety)
            # Opening the restored database upgrades an older schema.
            SqliteExpenseRepository(self.database).check()
        except (OSError, sqlite3.Error, StorageError) as exc:
            raise StorageError(
                f"The restore did not finish: {_reason(exc)} {_before(safety)}"
            ) from exc
        now = check_backup(self.database)
        if not (
            now.expense_count == restored_from.expense_count
            and now.total == restored_from.total
        ):
            raise StorageError(
                f"The restored database does not match the backup. {_before(safety)}"
            )
        return RestoreResult(restored_from, safety, now)

    def _safety_backup(self, readable: bool) -> Backup | None:
        """Make the safety backup that every restore needs first."""
        if not self.database.exists():
            return None
        try:
            if readable:
                return self.back_up(BackupKind.SAFETY)
            return self._exact_copy_as_safety()
        except BackupError as exc:
            raise RestoreRefusedError(
                f"The restore was not started, because the safety backup failed. {exc}"
            ) from exc

    def _exact_copy_as_safety(self) -> Backup:
        """Keep a byte-for-byte copy of a database SQLite cannot read."""
        made = self._clock()
        final = self._unused_name(BackupKind.SAFETY, made)
        partial = final.with_name(final.name + PARTIAL_SUFFIX)
        try:
            self.backups_folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.database, partial)
            if not _sha256(partial) == _sha256(self.database):
                raise OSError("the copy does not match the original")
            os.replace(partial, final)
        except OSError as exc:
            remove_quietly(partial)
            raise BackupError(
                f"PennyTrack could not copy {self.database}: {_reason(exc)}"
            ) from exc
        self.prune(BackupKind.SAFETY)
        return Backup(final, BackupKind.SAFETY, made, final.stat().st_size)

    def _copy_into_database(self, backup: Path) -> None:
        """Write the whole backup into the database in one SQLite transaction."""
        with open_read_only(backup) as source:
            target = sqlite3.connect(self.database)
            try:
                # pages=-1 copies everything in one step, so in one transaction.
                source.backup(target, pages=-1, progress=give_up_when_busy)
            finally:
                target.close()

    def _replace_database(self, backup: Path, safety: Backup | None) -> None:
        """Put a checked copy of the backup where an unreadable database was."""
        partial = self.database.with_name(self.database.name + ".restore.partial")
        self.database.parent.mkdir(parents=True, exist_ok=True)
        copy_database(backup, partial, read_only_source=True)
        try:
            check_backup(partial)
            # A journal left by a crash belongs to the old database. It must
            # not be applied to the new one, so it moves next to the safety copy.
            for suffix in _SIDE_FILES:
                side = self.database.with_name(self.database.name + suffix)
                if side.exists():
                    keep = (
                        safety.path.with_name(safety.path.name + suffix)
                        if safety is not None
                        else side.with_name(side.name + ".old")
                    )
                    os.replace(side, keep)
            os.replace(partial, self.database)
        except BaseException:
            remove_quietly(partial)
            raise

    # --- Helpers ---

    def _unused_name(self, kind: BackupKind, made: datetime.datetime) -> Path:
        """Return a free backup name; two backups in one second get -2, -3."""
        stem = f"pennytrack-{kind.value}-{made.strftime(_TIME_FORMAT)}"
        candidate = self.backups_folder / f"{stem}.db"
        number = 2
        while candidate.exists():
            candidate = self.backups_folder / f"{stem}-{number}.db"
            number += 1
        return candidate

    def _local_date(self, made: datetime.datetime) -> datetime.date:
        """Return the date of ``made`` in the clock's own time zone."""
        return made.astimezone(self._clock().tzinfo).date()


def _newest_first(backup: Backup) -> tuple[float, int, str]:
    """Sort key: newest first; in the same second, -3 before -2 before none."""
    match = _NAME.fullmatch(backup.path.name)
    number = int(match.group(3) or 1) if match is not None else 0
    return (-backup.made.timestamp(), -number, backup.path.name)


def _integrity_ok(connection: sqlite3.Connection) -> bool:
    rows = connection.execute("PRAGMA integrity_check").fetchall()
    return rows == [("ok",)]


def _tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name for (name,) in rows}


def _readable(database: Path) -> bool:
    """True when SQLite can open ``database`` and it passes the integrity check.

    A database that another program holds a lock on is not unreadable: it
    raises RestoreRefusedError instead. Treating it as damaged would rename
    a copy over a file that program is still writing (Step 21).
    """
    if not is_sqlite_file(database):
        return False
    try:
        with open_read_only(database) as connection:
            return _integrity_ok(connection)
    except sqlite3.Error as exc:
        if is_busy(exc):
            raise RestoreRefusedError(
                f"The restore was not started. {database_error(database, exc)}"
            ) from exc
        return False


def _require_same_expense_count(original: Path, copy: Path) -> None:
    """Check a new backup: intact, and with as many expenses as the original."""
    try:
        with open_read_only(original) as source, open_read_only(copy) as target:
            if not _integrity_ok(target):
                raise StorageError("the copy failed SQLite's integrity check.")
            if not _expense_count(source) == _expense_count(target):
                raise StorageError("the copy does not have every expense.")
    except sqlite3.Error as exc:
        raise StorageError(f"the copy cannot be checked: {exc}.") from exc


def _expense_count(connection: sqlite3.Connection) -> int:
    if "expenses" not in _tables(connection):
        return 0
    return int(connection.execute("SELECT COUNT(*) FROM expenses").fetchone()[0])


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _reason(exc: BaseException) -> str:
    """Return an error's reason as a sentence."""
    if isinstance(exc, OSError) and exc.strerror:
        return f"{exc.strerror}."
    text = str(exc)
    return text if text.endswith(".") else f"{text}."


def _before(safety: Backup | None) -> str:
    """Say where the data from before a restore is."""
    if safety is None:
        return "There was no database before the restore."
    return f"Your data before the restore is in {safety.path}."
