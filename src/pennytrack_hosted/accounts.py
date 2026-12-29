"""Who may come in: accounts and invitations, before anyone is known (ADR 0036).

The website cannot read these tables. It calls three functions in Postgres,
which answer one question each (migration 0003).
"""

import uuid
from typing import Protocol

from pennytrack.repository import StorageError
from pennytrack_hosted.request_database import RequestDatabase


class Accounts(Protocol):
    """What signing in needs to know. ``email`` is one that Google has checked."""

    def sign_in(self, google_id: str, email: str) -> uuid.UUID | None:
        """Return the account of a Google ID, or None if there is none."""

    def is_invited(self, email: str) -> bool:
        """Say whether an address has an invitation that can still be used."""

    def create(self, google_id: str, email: str) -> uuid.UUID | None:
        """Use up the invitation and make the account, or return None.

        Asking twice gives the same account.
        """

    def save_setting(self, account_id: uuid.UUID, key: str, value: str) -> None:
        """Save a setting of an account that has just been made."""


class NoAccounts:
    """Stands in for an app that is built without a database."""

    def sign_in(self, google_id: str, email: str) -> uuid.UUID | None:
        """There is nothing to look in."""
        raise StorageError("PennyTrack has no accounts yet.")

    def is_invited(self, email: str) -> bool:
        """There is nothing to look in."""
        raise StorageError("PennyTrack has no accounts yet.")

    def create(self, google_id: str, email: str) -> uuid.UUID | None:
        """There is nowhere to keep it."""
        raise StorageError("PennyTrack has no accounts yet.")

    def save_setting(self, account_id: uuid.UUID, key: str, value: str) -> None:
        """There is nowhere to keep it."""
        raise StorageError("PennyTrack has no accounts yet.")


class PostgresAccounts:
    """The accounts in Postgres."""

    def __init__(self, database: RequestDatabase) -> None:
        self._database = database

    def sign_in(self, google_id: str, email: str) -> uuid.UUID | None:
        """Return the account of a Google ID, and note its present address."""
        return self._ask("SELECT pennytrack.sign_in(%s, %s)", google_id, email)

    def is_invited(self, email: str) -> bool:
        """Say whether an address has an invitation that can still be used."""
        return self._ask("SELECT pennytrack.is_invited(%s)", email)

    def create(self, google_id: str, email: str) -> uuid.UUID | None:
        """Use up the invitation and make the account in one change."""
        return self._ask("SELECT pennytrack.create_account(%s, %s)", google_id, email)

    def save_setting(self, account_id: uuid.UUID, key: str, value: str) -> None:
        """Save it as the account itself, so Postgres checks whose it is."""
        with self._database.for_account(account_id) as storage:
            storage.save_setting(key, value)

    def _ask(self, question: str, *values: str):  # type: ignore[no-untyped-def]
        with self._database.without_account() as connection:
            row = connection.execute(question, values).fetchone()
        assert row is not None
        return row[0]
