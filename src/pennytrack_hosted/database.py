"""Check that the database has the version this website needs (ADR 0037).

The operator changes the database with ``scripts/migrate_database.py``. The
website only looks. An older version stops it from starting, so a host that is
updating keeps the version that works. A newer one is fine: a migration keeps
the website before it working, which may restart after the change.
"""

import threading

import psycopg

from pennytrack.repository import StorageError

# The newest migration this website needs. A test compares it with them.
REQUIRED_VERSION = 1
CONNECT_SECONDS = 10


class DatabaseVersionError(Exception):
    """Raised when the database is too old for this website."""


class DatabaseUnreachableError(Exception):
    """Raised when the database does not answer. It may only be asleep."""


def read_version(url: str) -> int:
    """Return the database's version, or 0 if it has none."""
    try:
        with psycopg.connect(url, connect_timeout=CONNECT_SECONDS) as connection:
            row = connection.execute(
                "SELECT version_num FROM pennytrack.schema_version"
            ).fetchone()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return 0
    except psycopg.OperationalError:
        # Without its cause, whose text can hold the database's address.
        raise DatabaseUnreachableError("The database does not answer.") from None
    return 0 if row is None else int(row[0])


class VersionCheck:
    """Looks at the database's version until it is good, and then never again."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._lock = threading.Lock()
        self._good = False

    def run(self) -> None:
        """Raise DatabaseVersionError or DatabaseUnreachableError if not good."""
        with self._lock:
            if self._good:
                return
            version = read_version(self._url)
            if version < REQUIRED_VERSION:
                raise DatabaseVersionError(
                    f"The database is at version {version}, but this website "
                    f"needs version {REQUIRED_VERSION}."
                )
            self._good = True

    def before_use(self) -> None:
        """Check before a request uses the database, with a message for members."""
        try:
            self.run()
        except (DatabaseVersionError, DatabaseUnreachableError):
            raise StorageError(
                "PennyTrack cannot reach its data right now. Nothing was changed. "
                "Please try again in a minute."
            ) from None
