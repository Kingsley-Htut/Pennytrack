"""Count checked files and exports, for any 24 hours (FR-58, ADR 0046).

A use is noted in a change of its own, before the page reads anything. So a request
that fails counts as well, and one that is refused costs almost nothing.
"""

import datetime
import uuid
from collections.abc import Callable
from typing import Protocol

from flask import g

from pennytrack.repository import LimitReachedError
from pennytrack_hosted.limits import EXPORT, FILE, MOST_USES
from pennytrack_hosted.member_pages import member_time_zone, member_today, utc_now
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase
from pennytrack_hosted.time_zones import UTC, time_in

# What was not done, for each kind.
_WORDS = {
    FILE: ("checked {} files", "Nothing was imported."),
    EXPORT: ("downloaded {} exports", "Nothing was downloaded this time."),
}


class NoteUse(Protocol):
    """Notes a use, or returns when the next one is possible."""

    def __call__(self, kind: str) -> datetime.datetime | None: ...


def no_limit(kind: str) -> None:
    """Never refuse, for an app that is built without a database."""


class DailyUses:
    """The notes in Postgres."""

    def __init__(
        self, database: RequestDatabase, current_account: Callable[[], uuid.UUID]
    ) -> None:
        self._database = database
        self._current_account = current_account

    def __call__(self, kind: str) -> datetime.datetime | None:
        """Note a use for the account that is asking."""
        if "database_connection" in g:
            # Two connections for one request could make all requests wait for
            # each other.
            raise RuntimeError("A use must be noted before the page reads anything.")
        with self._database.for_account(self._current_account()) as storage:
            if not isinstance(storage, PostgresStorage):
                raise TypeError("This storage cannot note a use.")
            again = storage.note_use(kind, MOST_USES[kind])
            if again is None and kind == EXPORT:
                # Before the file is sent, so a copy can never leave unnoticed.
                storage.note_event("exported")
            return again


def check_use(note: NoteUse, kind: str) -> None:
    """Note a use, or refuse it and say when it is possible again."""
    again = note(kind)
    if again is None:
        return
    done, nothing = _WORDS[kind]
    wait = max(1, round((again - utc_now()).total_seconds()))
    raise LimitReachedError(
        f"You have {done.format(MOST_USES[kind])} in the last 24 hours. {nothing} "
        f"You can go on {_when(again)}.",
        seconds=wait,
    )


def _when(again: datetime.datetime) -> str:
    """Return a moment as the member's clock shows it, such as "at 3:40 PM"."""
    zone = member_time_zone()
    # The next full minute, so that nobody comes a few seconds too early.
    later = again + datetime.timedelta(seconds=59)
    local = time_in(zone or UTC, later)
    hour, half = local.hour % 12 or 12, "AM" if local.hour < 12 else "PM"
    day = "" if local.date() == member_today() else "tomorrow "
    place = "" if zone else " UTC"
    return f"{day}at {hour}:{local.minute:02d} {half}{place}"
