"""Previewed imports of one account, in Postgres (ADR 0042).

On a Mac they are kept in memory (``pennytrack.web.import_drafts``). Here they
survive the website going to sleep, and Postgres keeps accounts apart. An account
keeps only its newest preview. It can be imported once, within an hour.
"""

import secrets
import uuid

import psycopg

from pennytrack.repository import StorageError
from pennytrack.web.import_drafts import DRAFT_SECONDS, ImportDraft
from pennytrack_hosted.postgres_repository import NOT_SAVED, plain_errors

MAX_NAME = 255
CSV = "csv"

_FORGET_OLD = "SELECT pennytrack.forget_old_previews()"
_STORE = """
    INSERT INTO pennytrack.import_previews
        (account_id, kind, code, file_name, content, new_rows, duplicate_rows,
         expires_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(secs => %s))
    ON CONFLICT (account_id) DO UPDATE
        SET kind = excluded.kind, code = excluded.code, file_name = excluded.file_name,
            content = excluded.content, new_rows = excluded.new_rows,
            duplicate_rows = excluded.duplicate_rows,
            expires_at = excluded.expires_at
"""
# Deleting and reading are one step, so two requests cannot both get it.
_TAKE = """
    DELETE FROM pennytrack.import_previews
    WHERE account_id = %s AND kind = %s AND code = %s AND expires_at > now()
    RETURNING file_name, content, new_rows, duplicate_rows
"""


class PostgresDrafts:
    """The previewed import of one account, inside one request's transaction."""

    def __init__(
        self, connection: psycopg.Connection, account_id: uuid.UUID, kind: str = CSV
    ) -> None:
        """``kind`` says which files these are. The newest of any kind is kept."""
        self._connection = connection
        self._account_id = account_id
        self._kind = kind

    def store(self, draft: ImportDraft) -> str:
        """Keep a draft instead of any earlier one. Return its one-time code.

        Everybody's old ones are cleared away first. A host that sleeps has no
        moment of its own for that.
        """
        code = secrets.token_urlsafe(24)
        # What a browser calls a file may hold characters that Postgres refuses.
        name = draft.file_name.encode(errors="replace").decode().replace("\0", "")
        values = (
            self._account_id,
            self._kind,
            code,
            name[:MAX_NAME],
            draft.text.encode(),
            draft.new_rows,
            list(draft.duplicate_rows),
            DRAFT_SECONDS,
        )
        with plain_errors():
            self._connection.execute(_FORGET_OLD)
            if self._connection.execute(_STORE, values).rowcount != 1:
                raise StorageError(NOT_SAVED)
        return code

    def take(self, code: str) -> ImportDraft | None:
        """Remove and return the draft for ``code``, or None if it is gone.

        It is really gone only if the request is saved. An import that fails can
        be tried again.
        """
        if "\0" in code:
            return None
        with plain_errors():
            row = self._connection.execute(
                _TAKE, (self._account_id, self._kind, code)
            ).fetchone()
        if row is None:
            return None
        file_name, content, new_rows, duplicate_rows = row
        return ImportDraft(content.decode(), file_name, new_rows, tuple(duplicate_rows))
