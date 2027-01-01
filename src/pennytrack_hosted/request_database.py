"""One database transaction for each request (ADR 0034).

A request opens its transaction when it first needs the database. If the
answer is a success, the transaction is saved before the answer is sent.
After any other answer, or an error, everything the request did is undone. The one
exception is a new preview of an import (``save_after_conflict``).
"""

import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Protocol

import psycopg
from flask import Flask, Response, g, make_response, request, session
from psycopg import IsolationLevel
from psycopg_pool import ConnectionPool

from pennytrack.repository import StorageError
from pennytrack.web.edition import Storage
from pennytrack.web.errors import error_response
from pennytrack_hosted.database import VersionCheck, encrypted
from pennytrack_hosted.postgres_repository import log_problem, plain_errors

# As many as the server's threads: one request uses one connection.
MOST_CONNECTIONS = 4
# Less than the 5 minutes after which a free database goes to sleep.
IDLE_SECONDS = 240
WAIT_SECONDS = 10
READ_ONLY_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

BUSY = "PennyTrack is busy or its database is waking up. Please try again in a minute."
NOT_CONFIRMED = (
    "PennyTrack could not confirm that your change was saved. Check whether it is "
    "there before you try again."
)


def use_account(connection: psycopg.Connection, account_id: uuid.UUID) -> None:
    """Say whose rows the rest of this transaction may see and change.

    Postgres keeps to it (ADR 0035), and forgets it when the transaction ends,
    so the next request on this connection starts without an account.
    """
    with plain_errors():
        connection.execute(
            "SELECT set_config('pennytrack.account_id', %s, true)", [str(account_id)]
        )


def save_after_conflict() -> None:
    """Save what this request did even if the answer is "409 Conflict".

    Call it only after the last change, and only if every change may stay.
    """
    g.save_after_conflict = True


class MakeStorage(Protocol):
    """Makes the storage for one account inside a request's transaction."""

    def __call__(
        self,
        connection: psycopg.Connection,
        account_id: uuid.UUID,
        *,
        for_change: bool,
    ) -> Storage: ...


class RequestDatabase:
    """Hands each request a storage, and ends its transaction properly."""

    def __init__(
        self,
        url: str,
        make_storage: MakeStorage,
        current_account: Callable[[], uuid.UUID],
    ) -> None:
        # The pool's own warnings name the database's address.
        logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)
        self.check = VersionCheck(url)
        self._make_storage = make_storage
        self._current_account = current_account
        self._pool = ConnectionPool(
            encrypted(url),
            # None while nobody visits: a pool that reconnects by itself would
            # keep a free database awake.
            min_size=0,
            max_size=MOST_CONNECTIONS,
            max_idle=IDLE_SECONDS,
            timeout=WAIT_SECONDS,
            # The database closes connections when it goes to sleep.
            check=ConnectionPool.check_connection,
            open=False,
        )

    def answer(self) -> None:
        """Raise StorageError if the database cannot be used now.

        The pool asks the database before it lends a connection.
        """
        with self.without_account():
            pass

    def close(self) -> None:
        """Close every connection."""
        self._pool.close()

    def register(self, app: Flask) -> None:
        """End every request's transaction before its answer is sent."""
        app.after_request(self._save_or_undo)
        app.teardown_request(self._give_back)

    def open_storage(self) -> Storage:
        """Open this request's transaction and return its storage."""
        account_id = self._current_account()
        connection = self._borrow()
        g.database_connection = connection
        for_change = request.method not in READ_ONLY_METHODS
        # A page that only shows something sees one moment of the data in all
        # its queries, and could not change anything even by mistake.
        connection.read_only = not for_change
        connection.isolation_level = (
            IsolationLevel.READ_COMMITTED
            if for_change
            else IsolationLevel.REPEATABLE_READ
        )
        use_account(connection, account_id)
        return self._make_storage(connection, account_id, for_change=for_change)

    @contextmanager
    def without_account(self) -> Iterator[psycopg.Connection]:
        """Lend a connection for one change, before anyone's account is known.

        Only signing in needs this (accounts.py). No account is set, so the
        rules hide every private row. The change is saved at the end, or undone
        after an error.
        """
        connection = self._borrow()
        try:
            connection.read_only = False
            connection.isolation_level = IsolationLevel.READ_COMMITTED
            with plain_errors():
                yield connection
                connection.commit()
        finally:
            self._pool.putconn(connection)

    @contextmanager
    def for_account(self, account_id: uuid.UUID) -> Iterator[Storage]:
        """Lend the storage of an account for one change of its own.

        A new account needs this: its request began before anyone was signed in.
        """
        with self.without_account() as connection:
            use_account(connection, account_id)
            yield self._make_storage(connection, account_id, for_change=True)

    def _borrow(self) -> psycopg.Connection:
        """Take a connection from the pool, or say that the database is busy."""
        self.check.before_use()
        self._pool.open()
        try:
            return self._pool.getconn()
        except psycopg.Error as error:
            log_problem(error)
            raise StorageError(BUSY) from None

    def _save_or_undo(self, response: Response) -> Response:
        """Save after a success and undo after anything else."""
        connection = g.get("database_connection")
        if connection is None:
            return response
        kept = response.status_code == 409 and g.get("save_after_conflict", False)
        save = kept or response.status_code < 400
        try:
            if save:
                connection.commit()
            else:
                connection.rollback()
        except psycopg.Error as error:
            log_problem(error)
            if not save:
                return response
            # The page may have a message such as "added" waiting for the next
            # one, which would not be true.
            session.pop("_flashes", None)
            return make_response(error_response(503, "Not confirmed", NOT_CONFIRMED))
        return response

    def _give_back(self, error: BaseException | None) -> None:
        """Return the connection, without anything left open in it."""
        connection = g.pop("database_connection", None)
        if connection is not None:
            # The pool undoes a transaction that is still open, and throws away
            # a connection that is broken.
            self._pool.putconn(connection)
