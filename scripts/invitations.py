"""Invite people to the hosted edition, and see or take back invitations.

This is for the operator. The website cannot make invitations, and its image
does not contain this file, so there is no page that an attacker could use
(ADR 0036).

Usage:
    python scripts/invitations.py add
    python scripts/invitations.py list
    python scripts/invitations.py remove

``add`` and ``remove`` ask for the Google address. PennyTrack sends no email:
tell the person yourself. An invitation can be used once, within 14 days.

The database's address comes from PENNYTRACK_MIGRATION_DATABASE_URL, or the
command asks for it without showing it. Neither belongs in the command itself,
because the Terminal remembers commands.
"""

import argparse
import getpass
import os
import re
import sys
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
            f"{email} has an account already and can sign in. Nothing was changed."
        )
    row = connection.execute(_ADD, [email, DAYS]).fetchone()
    assert row is not None
    print(f"DONE: {email} is invited until {row[0]:%Y-%m-%d %H:%M %Z}.")
    print("No email was sent. Tell them yourself.")


def show(connection: psycopg.Connection) -> None:
    """List every invitation that has not been used."""
    rows = connection.execute(_LIST).fetchall()
    for email, until, usable in rows:
        print(f"  {email}: {'until' if usable else 'EXPIRED on'} {until:%Y-%m-%d}")
    print(
        f"DONE: {len(rows)} unused {'invitation' if len(rows) == 1 else 'invitations'}."
    )


def remove(connection: psycopg.Connection, email: str) -> None:
    """Take back an invitation. An account that was made with it stays."""
    if connection.execute(_REMOVE, [email]).rowcount == 0:
        raise InvitationProblem(f"{email} has no unused invitation.")
    print(f"DONE: the invitation for {email} is gone.")


def main(
    argv: Sequence[str] | None = None, environment: Mapping[str, str] = os.environ
) -> int:
    """Run one command. Return 0 if it worked."""
    parser = argparse.ArgumentParser(description="Invite people to PennyTrack.")
    parser.add_argument("command", choices=("add", "list", "remove"))
    command = parser.parse_args(argv).command
    url = environment.get(URL_SETTING, "").strip()
    try:
        url = url or getpass.getpass("Database address (not shown): ").strip()
        email = "" if command == "list" else ask_for_email(environment)
        with psycopg.connect(encrypted(url), connect_timeout=15) as connection:
            if command == "add":
                add(connection, email)
            elif command == "list":
                show(connection)
            else:
                remove(connection, email)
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
