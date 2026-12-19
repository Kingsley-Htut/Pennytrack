"""One PennyTrack per database: the lock file (ADR 0026, FR-26, FR-39).

The Mac app, the menu, ``pennytrack serve``, ``pennytrack migrate-json`` and
``pennytrack import-csv --apply`` all take the same lock before they open a
database, so two of them never change one database at the same time. That
also keeps a restore from replacing a database that another PennyTrack has
open.

The lock is ``pennytrack.db.lock`` next to the database, held with an
exclusive ``flock``. The system releases a flock when the process ends in
any way, including a crash or a force quit, so a lock can never be left
stuck. The file itself stays and is reused.

While the lock is held, the file holds one line saying who holds it, such as
"pennytrack serve, process 1234". It is only shown in messages; the flock
alone decides who has the lock. A clean release empties the file, so a line
found by the next start means the last run ended without releasing it.

``flock`` exists on macOS and Linux only. Elsewhere, such as on Windows, the
commands run without a lock, as in 2.0 (see docs/known_limitations.md).
"""

import os
from pathlib import Path
from types import TracebackType

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

LOCK_SUFFIX = ".lock"
# The longest holder line shown in a message, against a damaged lock file.
_MAX_HOLDER_LENGTH = 200

# Who holds the lock, as the messages name them.
HOLDER_APP = "the PennyTrack app"
HOLDER_MENU = "the PennyTrack menu"
HOLDER_SERVE = "pennytrack serve"
HOLDER_MIGRATE_JSON = "pennytrack migrate-json"
HOLDER_IMPORT_CSV = "pennytrack import-csv"


class LockError(Exception):
    """The lock could not be taken. The message says why and what to do."""


class AlreadyRunningError(LockError):
    """Another PennyTrack holds the lock on this database."""

    def __init__(self, database: Path, holder: str | None) -> None:
        self.database = database
        self.holder = holder
        who = f" ({holder})" if holder else ""
        super().__init__(
            f"PennyTrack is already using {database}{who}. Quit it first, then "
            "try again."
        )


def lock_path_for(database: Path) -> Path:
    """Return the lock file of ``database``: the same name with ".lock" added."""
    return database.with_name(database.name + LOCK_SUFFIX)


def locking_supported() -> bool:
    """Return True where the lock works (macOS and Linux)."""
    return fcntl is not None


class DatabaseLock:
    """A held lock on one database. Release it with ``release()`` or ``with``.

    ``stale`` is True when the last PennyTrack to hold it ended without
    releasing it, for example after a crash or a force quit. ``held`` is False
    where locking is not supported and nothing was locked.
    """

    def __init__(self, path: Path, fd: int | None, *, stale: bool) -> None:
        self.path = path
        self.stale = stale
        self._fd = fd

    @property
    def held(self) -> bool:
        """True until released, on systems where the lock works."""
        return self._fd is not None

    def release(self) -> None:
        """Empty the lock file and let go of the lock. Safe to call twice."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            # Empty, so the next start can tell a clean stop from a crash.
            os.ftruncate(fd, 0)
        finally:
            # Closing the file also releases the flock.
            os.close(fd)

    def __enter__(self) -> "DatabaseLock":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.release()


def acquire_lock(
    database: Path, holder: str, *, pid: int | None = None
) -> DatabaseLock:
    """Take the lock on ``database`` for ``holder``, without waiting.

    Creates the database's folder and the lock file if they are missing, as
    opening the database would. Raises ``AlreadyRunningError`` if another
    PennyTrack holds the lock, and ``LockError`` if the lock file cannot be
    created or locked.
    """
    path = lock_path_for(database)
    if fcntl is None:
        return DatabaseLock(path, None, stale=False)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        raise LockError(
            f"PennyTrack cannot create its lock file {path}: "
            f"{exc.strerror or exc}. The folder must be one you can write to."
        ) from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder_now = _read_holder(fd)
        os.close(fd)
        raise AlreadyRunningError(database, holder_now) from None
    except OSError as exc:
        os.close(fd)
        raise LockError(
            f"PennyTrack cannot lock {path}: {exc.strerror or exc}."
        ) from exc
    try:
        stale = bool(_read_holder(fd))
        line = f"{holder}, process {os.getpid() if pid is None else pid}\n"
        os.ftruncate(fd, 0)
        os.pwrite(fd, line.encode("utf-8"), 0)
    except OSError as exc:
        os.close(fd)
        raise LockError(
            f"PennyTrack cannot write its lock file {path}: {exc.strerror or exc}."
        ) from exc
    return DatabaseLock(path, fd, stale=stale)


def _read_holder(fd: int) -> str | None:
    """Return the first line of the lock file, made safe to show, or None."""
    try:
        data = os.pread(fd, _MAX_HOLDER_LENGTH * 4, 0)
    except OSError:
        return None
    first = data.decode("utf-8", errors="replace").split("\n", 1)[0]
    shown = "".join(char for char in first if char.isprintable()).strip()
    return shown[:_MAX_HOLDER_LENGTH] or None
