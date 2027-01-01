"""Check that the database has the version this website needs (ADR 0037).

The operator changes the database with ``scripts/migrate_database.py``. The
website only looks. An older version stops it from starting, so a host that is
updating keeps the version that works. A newer one is fine: a migration keeps
the website before it working, which may restart after the change.
"""

import logging
import threading

import psycopg
from psycopg import conninfo

from pennytrack.repository import StorageError

_LOGGER = logging.getLogger("pennytrack.database")

# The newest migration this website needs. A test compares it with them.
REQUIRED_VERSION = 11
CONNECT_SECONDS = 10
# Ways to connect that are always encrypted. Without one of them, Postgres may
# quietly go on in plain text.
ENCRYPTED_MODES = frozenset({"require", "verify-ca", "verify-full"})


class DatabaseVersionError(Exception):
    """Raised when the database is too old for this website."""


class DatabaseLoginError(Exception):
    """Raised when the website was given a login that is not the restricted one."""


class DatabaseUnreachableError(Exception):
    """Raised when the database does not answer. It may only be asleep."""


def is_nearby(url: str) -> bool:
    """Say whether the database is on this computer or in its own containers.

    Only a container's name, such as "db", has no dot. A database elsewhere is
    always reached through a full name or a number.
    """
    parts = conninfo.conninfo_to_dict(url)
    host = str(parts.get("host") or "")
    if parts.get("hostaddr") or not host:
        return False
    return host == "127.0.0.1" or not set(host) & set(".:/,")


def encrypted(url: str) -> str:
    """Return ``url`` so that a database elsewhere is reached encrypted."""
    mode = conninfo.conninfo_to_dict(url).get("sslmode")
    if is_nearby(url) or mode in ENCRYPTED_MODES:
        return url
    return conninfo.make_conninfo(url, sslmode="require")


# Whether this login could go around the rules that keep accounts apart (ADR
# 0035): by its own powers, as a member of another role, or as an owner.
TOO_POWERFUL = """
    SELECT rolsuper OR rolbypassrls OR rolcreaterole
        OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
        OR EXISTS (SELECT FROM pg_class c WHERE c.relowner = r.oid
                   AND c.relnamespace = 'pennytrack'::regnamespace)
    FROM pg_roles r WHERE rolname = session_user
"""


def read_version(url: str) -> int:
    """Return the database's version, or 0 if it has none.

    Refuses to go on with a login that the rules do not bind.
    """
    try:
        with psycopg.connect(url, connect_timeout=CONNECT_SECONDS) as connection:
            row = connection.execute(
                "SELECT version_num FROM pennytrack.schema_version"
            ).fetchone()
            power = connection.execute(TOO_POWERFUL).fetchone()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        return 0
    except psycopg.errors.InsufficientPrivilege:
        raise DatabaseLoginError(
            "This database login may not read PennyTrack's tables."
        ) from None
    except psycopg.OperationalError:
        # Without its cause, whose text can hold the database's address.
        raise DatabaseUnreachableError("The database does not answer.") from None
    if power != (False,):
        raise DatabaseLoginError(
            "This database login has too much power. Use pennytrack_app, never "
            "the administrator's login."
        )
    return 0 if row is None else int(row[0])


class VersionCheck:
    """Looks at the database's version until it is good, and then never again."""

    def __init__(self, url: str) -> None:
        self._url = encrypted(url)
        self._lock = threading.Lock()
        self._good = False

    def run(self) -> None:
        """Raise one of the errors above if it is not good."""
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
        except (
            DatabaseVersionError,
            DatabaseLoginError,
            DatabaseUnreachableError,
        ) as error:
            # Their words are our own. They name no address and nobody.
            _LOGGER.warning("%s", error)
            raise StorageError(
                "PennyTrack cannot reach its data right now. Nothing was changed. "
                "Please try again in a minute."
            ) from None
