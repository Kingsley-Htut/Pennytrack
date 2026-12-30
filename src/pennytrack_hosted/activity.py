"""What happened to an account lately, for its member to look at (NFR-36, ADR 0047)."""

from dataclasses import dataclass

from pennytrack.web.context import repository
from pennytrack.web.formatting import time_label
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.time_zones import UTC, time_in

SHOWN = 20
# In the order of a visit. A test compares them with what Postgres allows.
WORDS = {
    "account_created": "Account created",
    "signed_in": "Signed in",
    "signed_out": "Signed out",
    "refused_blocked": "Sign-in refused, because access was stopped",
    "blocked": "Access stopped by the person who runs PennyTrack",
    "unblocked": "Access given back",
    "exported": "Data downloaded",
    "imported_everything": "Everything imported from a file",
    "account_deleted": "Account deleted",
}


@dataclass(frozen=True)
class Activity:
    """One event as Settings shows it."""

    words: str
    time: str
    moment: str


def recent_activity(zone: str | None) -> list[Activity]:
    """Return the newest events, newest first. Another storage has none."""
    storage = repository()
    if not isinstance(storage, PostgresStorage):
        return []
    suffix = "" if zone else " UTC"
    return [
        Activity(
            WORDS[event.kind],
            time_label(time_in(zone or UTC, event.happened_at)) + suffix,
            event.happened_at.isoformat(),
        )
        for event in storage.security_events(SHOWN)
    ]
