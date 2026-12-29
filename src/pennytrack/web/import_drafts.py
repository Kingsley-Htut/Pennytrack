"""Previewed CSV imports, kept in memory until they are imported (ADR 0017).

A browser cannot send the same file twice, so the Import / Export page keeps
the text it previewed under a random one-time code. The Import buttons send
only the code, and the import uses exactly that text, checked again.

A draft belongs to an owner: the account in the hosted edition, and always the
same one on a Mac. Nobody else can take it, even with its code, and nobody's
drafts push out another owner's.

Nothing here is written to disk. A restart forgets every draft, and so does
taking one: a preview can be imported once.
"""

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

EXTENSION_KEY = "pennytrack_import_drafts"
KEEP_DRAFTS = 5
DRAFT_SECONDS = 60 * 60


@dataclass(frozen=True)
class ImportDraft:
    """A previewed file and what the user was shown about it.

    ``duplicate_rows`` holds the row numbers of the duplicates, so an import
    can tell whether the stored expenses changed after the preview.
    """

    text: str
    file_name: str
    new_rows: int
    duplicate_rows: tuple[int, ...]


class ImportDrafts:
    """A small store of previewed imports that is safe to use from threads.

    Waitress serves requests on several threads, so every access holds a lock.
    Only the newest ``keep`` drafts of each owner are kept, each for ``seconds``
    seconds.
    ``clock`` returns the time in seconds; tests replace it.
    """

    def __init__(
        self,
        *,
        keep: int = KEEP_DRAFTS,
        seconds: float = DRAFT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if keep < 1 or seconds <= 0:
            raise ValueError("keep and seconds must be greater than zero.")
        self._keep = keep
        self._seconds = seconds
        self._clock = clock
        self._lock = threading.Lock()
        # By owner and code, oldest first.
        self._drafts: OrderedDict[tuple[str, str], tuple[float, ImportDraft]]
        self._drafts = OrderedDict()

    def store(self, draft: ImportDraft, owner: str = "") -> str:
        """Keep an owner's draft and return its new one-time code."""
        code = secrets.token_urlsafe(24)
        with self._lock:
            self._forget_expired()
            self._drafts[owner, code] = (self._clock() + self._seconds, draft)
            theirs = [key for key in self._drafts if key[0] == owner]
            for key in theirs[: -self._keep]:
                del self._drafts[key]
        return code

    def take(self, code: str, owner: str = "") -> ImportDraft | None:
        """Remove and return an owner's draft for ``code``, or None if they have
        no such draft.
        """
        with self._lock:
            self._forget_expired()
            entry = self._drafts.pop((owner, code), None)
        return None if entry is None else entry[1]

    def __len__(self) -> int:
        """Return how many drafts are still waiting."""
        with self._lock:
            self._forget_expired()
            return len(self._drafts)

    def _forget_expired(self) -> None:
        now = self._clock()
        expired = [key for key, (until, _) in self._drafts.items() if until <= now]
        for key in expired:
            del self._drafts[key]
