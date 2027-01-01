"""Remember who is signed in (ADR 0036).

The browser keeps a long random code in a cookie of its own. The database keeps
only the code's fingerprint, and decides how long the session lasts (migration
0004). The cookie is signed as well, so a made-up code never reaches the
database, and nobody can keep a free database awake with them.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from typing import Protocol

from flask import Flask, Response, g, request
from itsdangerous import BadSignature, Signer

from pennytrack.repository import StorageError
from pennytrack_hosted.request_database import RequestDatabase

# The prefix makes browsers insist on Secure, on the whole website and on this
# exact host, like the cookie for forms and messages (app.py).
COOKIE = "__Host-pennytrack-session"
# 256 random bits. Guidelines ask for at least 128.
CODE_BYTES = 32


@dataclass(frozen=True)
class Member:
    """Who is signed in."""

    account_id: uuid.UUID
    email: str


@dataclass(frozen=True)
class Use:
    """What the database says about a code."""

    member: Member
    renewed: bool


def signed_in_account() -> uuid.UUID:
    """Return the account of the member who is asking.

    ``Sessions.member()`` found them before the page began. Without a member
    this is an error, so a mistake can never open somebody's data.
    """
    member = g.get("member")
    if member is None:
        raise RuntimeError("Nobody is signed in.")
    return member.account_id


class SessionStore(Protocol):
    """Where sessions are kept. It only ever sees fingerprints."""

    def start(self, account_id: uuid.UUID, code_hash: bytes) -> bool:
        """Start a session, or return False for a blocked account."""

    def use(self, code_hash: bytes, new_hash: bytes) -> Use | None:
        """Return whose session it is, or None. It may store the new code."""

    def end(self, code_hash: bytes) -> None:
        """Sign out at once. A session that has ended already is no problem."""

    def replace(self, code_hash: bytes) -> None:
        """End a session because the browser gets a new one. Nobody signed out."""


class NoSessions:
    """Stands in for an app that is built without a database."""

    def start(self, account_id: uuid.UUID, code_hash: bytes) -> bool:
        """There is nowhere to keep it."""
        raise StorageError("PennyTrack has no sessions yet.")

    def use(self, code_hash: bytes, new_hash: bytes) -> Use | None:
        """Nobody can be signed in."""
        return None

    def end(self, code_hash: bytes) -> None:
        """There is nothing to end."""

    def replace(self, code_hash: bytes) -> None:
        """There is nothing to end."""


class PostgresSessions:
    """The sessions in Postgres, through functions that answer one question."""

    def __init__(self, database: RequestDatabase) -> None:
        self._database = database

    def start(self, account_id: uuid.UUID, code_hash: bytes) -> bool:
        """Start a session, or return False for a blocked account."""
        with self._database.without_account() as connection:
            row = connection.execute(
                "SELECT pennytrack.start_session(%s, %s)", [account_id, code_hash]
            ).fetchone()
        return row == (True,)

    def use(self, code_hash: bytes, new_hash: bytes) -> Use | None:
        """Return whose session it is, or None. It may store the new code.

        This is a change of its own, saved before the request does anything else:
        a page that fails must not undo it.
        """
        with self._database.without_account() as connection:
            row = connection.execute(
                "SELECT account, address, renewed FROM pennytrack.use_session(%s, %s)",
                [code_hash, new_hash],
            ).fetchone()
        if row is None:
            return None
        return Use(Member(row[0], row[1]), row[2])

    def end(self, code_hash: bytes) -> None:
        """End a session at once."""
        with self._database.without_account() as connection:
            connection.execute("SELECT pennytrack.end_session(%s)", [code_hash])

    def replace(self, code_hash: bytes) -> None:
        """End a session that a new one takes the place of."""
        with self._database.without_account() as connection:
            connection.execute("SELECT pennytrack.replace_session(%s)", [code_hash])


def fingerprint(code: str) -> bytes:
    """Return what the database keeps instead of the code.

    A plain SHA-256 is enough for a random code: unlike a password, there is
    nothing to guess.
    """
    return hashlib.sha256(code.encode("ascii")).digest()


class Sessions:
    """Signs people in and out, and says who is asking.

    Each request asks the database at most once.
    """

    def __init__(self, secret_key: str, store: SessionStore) -> None:
        self._store = store
        self._signer = Signer(
            secret_key, salt="pennytrack-session", digest_method=hashlib.sha256
        )

    def register(self, app: Flask) -> None:
        """Send the browser its new code with whatever this request answers."""
        app.after_request(self._set_cookie)

    def sign_in(self, account_id: uuid.UUID) -> bool:
        """Start a new session in this browser. False means it is blocked.

        A session that the browser already had ends, so a code that somebody
        planted there or copied is worth nothing afterwards.
        """
        before = self._code()
        code = secrets.token_urlsafe(CODE_BYTES)
        if not self._store.start(account_id, fingerprint(code)):
            return False
        if before is not None:
            self._store.replace(fingerprint(before))
        self._keep(code)
        return True

    def sign_out(self) -> None:
        """End the session at once, here and in the database.

        If the database does not answer, the error is passed on and the cookie
        stays: saying "signed out" would not be true.
        """
        code = self._code()
        if code is not None:
            self._store.end(fingerprint(code))
        self.forget()

    def member(self) -> Member | None:
        """Return who is signed in, or None."""
        if "member" not in g:
            # Set first: if the database does not answer, the page that says so
            # asks again, and must not fail as well.
            g.member = None
            g.session_ended = False
            code = self._code()
            if code is not None:
                g.member = self._ask(code)
        return g.member

    def has_ended(self) -> bool:
        """Say whether this browser still had the code of a session that ended."""
        return self.member() is None and g.session_ended

    def _ask(self, code: str) -> Member | None:
        new_code = secrets.token_urlsafe(CODE_BYTES)
        use = self._store.use(fingerprint(code), fingerprint(new_code))
        if use is None:
            self.forget()
            g.session_ended = True
            return None
        if use.renewed:
            self._keep(new_code)
        return use.member

    def _code(self) -> str | None:
        """Return the code in the cookie, if this website signed it."""
        value = request.cookies.get(COOKIE)
        if value is None:
            return None
        try:
            return self._signer.unsign(value).decode("ascii")
        except (BadSignature, UnicodeDecodeError):
            return None

    def _keep(self, code: str) -> None:
        g.session_cookie = self._signer.sign(code).decode("ascii")

    def forget(self) -> None:
        """Make this browser forget its code. The session itself has to end too."""
        g.session_cookie = ""

    @staticmethod
    def _set_cookie(response: Response) -> Response:
        """Send the browser its new code, or tell it to forget the old one."""
        value = g.get("session_cookie")
        if value is not None:
            # Without a date the browser forgets it when it is closed. The
            # database decides when the session ends in any case.
            response.set_cookie(
                COOKIE,
                value,
                max_age=None if value else 0,
                path="/",
                secure=True,
                httponly=True,
                samesite="Lax",
            )
        return response
