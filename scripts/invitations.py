"""Decide who may use the hosted edition: invitations and blocked accounts.

This is for the operator. The website cannot make invitations, and its image
does not contain this file, so there is no page that an attacker could use
(ADR 0036).

Usage:
    python scripts/invitations.py add
    python scripts/invitations.py list
    python scripts/invitations.py remove
    python scripts/invitations.py block
    python scripts/invitations.py unblock

All but ``list`` ask for the Google address. PennyTrack sends no email:
tell the person yourself. An invitation can be used once, within 14 days.

``block`` signs somebody out everywhere at once and keeps them out. Nothing of
theirs is deleted, and ``unblock`` lets them in again.

The database's address comes from PENNYTRACK_MIGRATION_DATABASE_URL, or the
command asks for it without showing it. Neither belongs in the command itself,
because the Terminal remembers commands.
"""

import argparse
import getpass
import os
import re
import sys
import uuid
from collections.abc import Mapping, Sequence

import psycopg

from pennytrack_hosted.database import encrypted

URL_SETTING = "PENNYTRACK_MIGRATION_DATABASE_URL"
EMAIL_SETTING = "PENNYTRACK_INVITE_EMAIL"
DAYS = 14
# Plain characters only, as in the database (migration 0003). Letters from other
# alphabets can look the same as these and belong to somebody else.
EMAIL = re.compile(r"[!-?A-~]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", re.ASCII)
LONGEST_EMAIL = 254

_ADD = """
    INSERT INTO pennytrack.invitations (email, expires_at)
    VALUES (%s, now() + make_interval(days => %s))
    ON CONFLICT (email_key) DO UPDATE
        SET email = excluded.email, created_at = excluded.created_at,
            expires_at = excluded.expires_at
    RETURNING expires_at
"""
_HAS_ACCOUNT = """
    SELECT EXISTS (
        SELECT FROM pennytrack.google_identities
        WHERE lower(email COLLATE "C") = lower(%s::text COLLATE "C")
    )
"""
_LIST = """
    SELECT email, expires_at, expires_at > now()
    FROM pennytrack.invitations ORDER BY expires_at, email_key
"""
_REMOVE = """
    DELETE FROM pennytrack.invitations
    WHERE email_key = lower(%s::text COLLATE "C")
"""


# The address is the one that Google named at the last sign-in.
_BLOCK = """
    UPDATE pennytrack.accounts SET blocked_at = now()
    WHERE blocked_at IS NULL AND id IN (
        SELECT account_id FROM pennytrack.google_identities
        WHERE lower(email COLLATE "C") = lower(%s::text COLLATE "C")
    )
    RETURNING id
"""
_UNBLOCK = """
    UPDATE pennytrack.accounts SET blocked_at = NULL
    WHERE blocked_at IS NOT NULL AND id IN (
        SELECT account_id FROM pennytrack.google_identities
        WHERE lower(email COLLATE "C") = lower(%s::text COLLATE "C")
    )
    RETURNING id
"""
_LIST_MEMBERS = """
    SELECT i.email, a.blocked_at
    FROM pennytrack.google_identities i JOIN pennytrack.accounts a
        ON a.id = i.account_id
    ORDER BY lower(i.email COLLATE "C"), a.id
"""

MOST_EVENTS = 50
_EVENTS = """
    SELECT happened_at AT TIME ZONE 'UTC', kind, account_id
    FROM pennytrack.security_events ORDER BY happened_at DESC, id DESC LIMIT %s
"""
_REFUSED = """
    SELECT day, times FROM pennytrack.refused_strangers
    WHERE day > (now() AT TIME ZONE 'UTC')::date - 7 ORDER BY day
"""


class InvitationProblem(Exception):
    """Raised with a message for the operator when nothing should be done."""


def ask_for_email(environment: Mapping[str, str]) -> str:
    """Return the address to work with, or refuse one that cannot be right."""
    email = environment.get(EMAIL_SETTING, "").strip()
    try:
        email = email or input("Their Google address: ").strip()
    except EOFError:
        raise InvitationProblem("No address was given. Nothing was changed.") from None
    if len(email) > LONGEST_EMAIL or EMAIL.fullmatch(email) is None:
        raise InvitationProblem(
            "That is not an email address in plain letters. Nothing was changed."
        )
    return email


def add(connection: psycopg.Connection, email: str) -> None:
    """Invite somebody, or give an invitation 14 new days."""
    if connection.execute(_HAS_ACCOUNT, [email]).fetchone() == (True,):
        raise InvitationProblem(
            f"{email} has an account already, so nothing was changed. "
            "If it is blocked, use unblock."
        )
    row = connection.execute(_ADD, [email, DAYS]).fetchone()
    assert row is not None
    print(f"DONE: {email} is invited until {row[0]:%Y-%m-%d %H:%M %Z}.")
    print("No email was sent. Tell them yourself.")


def show(connection: psycopg.Connection) -> None:
    """List the members, and every invitation that has not been used."""
    members = connection.execute(_LIST_MEMBERS).fetchall()
    for email, blocked_at in members:
        state = "member" if blocked_at is None else f"BLOCKED on {blocked_at:%Y-%m-%d}"
        print(f"  {email}: {state}")
    rows = connection.execute(_LIST).fetchall()
    for email, until, usable in rows:
        state = "invited until" if usable else "invitation EXPIRED on"
        print(f"  {email}: {state} {until:%Y-%m-%d}")
    print(f"DONE: {len(members)} with an account, {len(rows)} invited.")


def remove(connection: psycopg.Connection, email: str) -> None:
    """Take back an invitation. An account that was made with it stays."""
    if connection.execute(_REMOVE, [email]).rowcount == 0:
        raise InvitationProblem(f"{email} has no unused invitation.")
    print(f"DONE: the invitation for {email} is gone.")


def end_sessions(
    connection: psycopg.Connection, accounts: Sequence[tuple[uuid.UUID]]
) -> None:
    """Sign these accounts out in every browser."""
    connection.execute(
        "DELETE FROM pennytrack.sessions WHERE account_id = ANY (%s)",
        [[account for (account,) in accounts]],
    )


def note(
    connection: psycopg.Connection, accounts: Sequence[tuple[uuid.UUID]], kind: str
) -> None:
    """Record what was done to these accounts, and clear away what is too old."""
    connection.execute("SELECT pennytrack.forget_old_events()")
    connection.execute(
        "INSERT INTO pennytrack.security_events (account_id, kind) "
        "SELECT unnest(%s::uuid[]), %s",
        [[account for (account,) in accounts], kind],
    )


def events(connection: psycopg.Connection) -> None:
    """Show the newest security events. No address is shown."""
    rows = connection.execute(_EVENTS, [MOST_EVENTS]).fetchall()
    for happened_at, kind, account in reversed(rows):
        print(f"  {happened_at:%Y-%m-%d %H:%M} UTC  {kind:<20} {account}")
    refused = connection.execute(_REFUSED).fetchall()
    for day, times in refused:
        print(f"  {day:%Y-%m-%d}: {times} refused without an invitation")
    print(f"DONE: {len(rows)} events shown, newest last. They are kept for 90 days.")


def block(connection: psycopg.Connection, email: str) -> None:
    """Sign somebody out everywhere and keep them out."""
    blocked = connection.execute(_BLOCK, [email]).fetchall()
    if not blocked:
        raise InvitationProblem(f"{email} has no account that could be blocked.")
    end_sessions(connection, blocked)
    note(connection, blocked, "blocked")
    print(f"DONE: {email} is signed out everywhere and cannot sign in.")
    print("Nothing was deleted.")


def unblock(connection: psycopg.Connection, email: str) -> None:
    """Let somebody sign in again."""
    unblocked = connection.execute(_UNBLOCK, [email]).fetchall()
    if not unblocked:
        raise InvitationProblem(f"{email} is not blocked.")
    # A sign-in that was under way during the block must not come back to life.
    end_sessions(connection, unblocked)
    note(connection, unblocked, "unblocked")
    print(f"DONE: {email} can sign in again.")


# Those that need an address, and those that only show something.
COMMANDS = {"add": add, "remove": remove, "block": block, "unblock": unblock}
SHOWING = {"list": show, "events": events}


def main(
    argv: Sequence[str] | None = None, environment: Mapping[str, str] = os.environ
) -> int:
    """Run one command. Return 0 if it worked."""
    parser = argparse.ArgumentParser(description="Decide who may use PennyTrack.")
    parser.add_argument("command", choices=(*SHOWING, *COMMANDS))
    command = parser.parse_args(argv).command
    url = environment.get(URL_SETTING, "").strip()
    try:
        url = url or getpass.getpass("Database address (not shown): ").strip()
        email = "" if command in SHOWING else ask_for_email(environment)
        with psycopg.connect(encrypted(url), connect_timeout=15) as connection:
            if command in SHOWING:
                SHOWING[command](connection)
            else:
                COMMANDS[command](connection, email)
    except InvitationProblem as problem:
        print(f"STOP: {problem}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        # The error's own text can show the address, so only its kind is named.
        print(f"STOP: the database said no ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
