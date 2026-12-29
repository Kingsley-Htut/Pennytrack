"""A real Postgres for the tests that need one (NFR-28, NFR-31).

``PENNYTRACK_TEST_DATABASE_URL`` names a Postgres where the tests may make and
remove databases. Without it those tests are skipped on a developer's
computer, but fail on GitHub, where a skipped test could hide a real problem.
"""

import os
import secrets
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from urllib.parse import urlsplit

import psycopg
from psycopg import conninfo, sql

URL_SETTING = "PENNYTRACK_TEST_DATABASE_URL"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
HOW_TO_RUN = "run zsh scripts/test_with_postgres.zsh to include the Postgres tests"


class PostgresMissingError(Exception):
    """Raised when there is no Postgres to test with."""


class UnsafePostgresError(Exception):
    """Raised when the tests were pointed at another computer's Postgres."""


def on_github(environment: Mapping[str, str]) -> bool:
    """Say whether the tests run on GitHub Actions."""
    return environment.get("GITHUB_ACTIONS", "").lower() == "true"


def test_server(environment: Mapping[str, str]) -> str:
    """Return the address of the Postgres to test with.

    The tests make and remove databases, so only this computer's Postgres is
    accepted. A mistake can then never reach the one online.
    """
    url = environment.get(URL_SETTING, "").strip()
    if not url:
        raise PostgresMissingError(f"{URL_SETTING} is not set.")
    parts = conninfo.conninfo_to_dict(url)
    if parts.get("host") not in LOCAL_HOSTS or parts.get("hostaddr"):
        raise UnsafePostgresError(f"{URL_SETTING} must name this computer.")
    return url


APP_LOGIN = "pennytrack_app"


def signed_in_as(address: str, name: str, password: str) -> str:
    """Return ``address`` for another login."""
    parts = urlsplit(address)
    place = parts.netloc.rpartition("@")[2]
    return parts._replace(netloc=f"{name}:{password}@{place}").geturl()


def as_operator(address: str) -> str:
    """Return ``address`` for the test server's administrator.

    No rule binds that login, so it can prepare and look at everything.
    """
    server = urlsplit(test_server(os.environ))
    return urlsplit(address)._replace(netloc=server.netloc).geturl()


# pytest would take the name for a test.
test_server.__test__ = False  # type: ignore[attr-defined]


@contextmanager
def temporary_database(server: str, copy_of: str = "template1") -> Iterator[str]:
    """Make a database, return its address and remove it afterwards.

    It is empty, or a copy of the database named ``copy_of``.
    """
    name = f"pennytrack_test_{secrets.token_hex(8)}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(name), sql.Identifier(copy_of)
            )
        )
        try:
            yield urlsplit(server)._replace(path=f"/{name}").geturl()
        finally:
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )
