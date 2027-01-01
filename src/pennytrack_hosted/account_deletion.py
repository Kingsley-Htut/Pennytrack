"""Delete an account, and remember that it was deleted (FR-56, ADR 0048).

A restored backup would bring deleted accounts back. So each deletion is also noted in a
small list in another database, which restoring the main one cannot touch. The operator
deletes those accounts again after a restore (scripts/deleted_accounts.py).

The list gets the random account ID and nothing else. This website can only add to it.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import psycopg

from pennytrack.repository import StorageError
from pennytrack_hosted.database import CONNECT_SECONDS, TOO_POWERFUL, encrypted
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase

# The website's login for the list may call one function and see no table.
_SEES_THE_LIST = """
    SELECT has_table_privilege('pennytrack.deleted_accounts',
                               'SELECT, INSERT, UPDATE, DELETE, TRUNCATE')
"""

DeleteAccount = Callable[[], None]


class ListError(StorageError):
    """Raised when a deletion could not be noted in the list."""


class NotDeletedError(Exception):
    """Raised when nothing was deleted. Its text is for the log, and names nobody."""


class NotConfirmedError(Exception):
    """Raised when the last step got no answer, so nobody can say what happened."""


def no_deletion() -> None:
    """Stand in for an app that is built without a database."""
    raise NotDeletedError("there is no database")


class DeletedAccounts:
    """The list of deleted accounts, in its own database."""

    def __init__(self, url: str) -> None:
        self._url = encrypted(url)

    def add(self, account_id: uuid.UUID) -> None:
        """Note an account, and save that at once. Adding it twice is no problem.

        It connects only when somebody deletes an account, which is rare. Keeping a
        connection would keep a second free database awake.
        """
        with self._connected() as connection:
            connection.execute(
                "SELECT pennytrack.remember_deleted_account(%s)", [account_id]
            )

    def answer(self) -> None:
        """Raise ListError if the list could not be used now. It adds nothing."""
        with self._connected():
            pass

    @contextmanager
    def _connected(self) -> Iterator[psycopg.Connection]:
        try:
            with psycopg.connect(
                self._url, connect_timeout=CONNECT_SECONDS
            ) as connection:
                for question in (TOO_POWERFUL, _SEES_THE_LIST):
                    if connection.execute(question).fetchone() != (False,):
                        raise ListError("the list's login has too much power")
                yield connection
        except psycopg.Error as error:
            # Without its text, which can hold the database's address.
            kind = type(error).__name__
            raise ListError(f"the list said no ({kind})") from None


class AccountDeletion:
    """Deletes the account of whoever is asking."""

    def __init__(
        self,
        database: RequestDatabase,
        deleted: DeletedAccounts,
        current_account: Callable[[], uuid.UUID],
    ) -> None:
        self._database = database
        self._deleted = deleted
        self._current_account = current_account

    def __call__(self) -> None:
        """Delete everything, note it in the list, and only then save.

        In this order nobody is deleted without being on the list. The other way round,
        a list that does not answer would leave a deletion that a backup can undo.
        """
        account_id = self._current_account()
        noted = False
        try:
            with self._database.for_account(account_id) as storage:
                if not isinstance(storage, PostgresStorage):
                    raise TypeError("This storage cannot delete an account.")
                if not storage.delete_account():
                    # Another click was faster, and has noted it.
                    return
                self._deleted.add(account_id)
                noted = True
        except ListError as error:
            raise NotDeletedError(str(error)) from None
        except StorageError:
            if noted:
                raise NotConfirmedError from None
            raise NotDeletedError("the main database said no") from None
