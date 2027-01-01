"""Keep the list of deleted accounts, and delete them again after a restore.

This is for the operator. The list is in a database of its own, on another server than
the main one, so that restoring the main one cannot take it back in time (ADR 0048). It
holds random account IDs and times, and nothing else.

Usage:
    python scripts/deleted_accounts.py set-up
    python scripts/deleted_accounts.py show
    python scripts/deleted_accounts.py again

``set-up`` makes the table and the website's login for the list, which can only add to
it. Running it once more changes the login's password and nothing else.

``again`` is for after a restore, before the website opens. It asks for both databases,
says what it found and asks before it deletes.

The addresses come from PENNYTRACK_LIST_DATABASE_URL and
PENNYTRACK_MIGRATION_DATABASE_URL, or the command asks for them without showing them.
Neither belongs in the command itself, because the Terminal remembers commands.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Callable, Mapping, Sequence

import psycopg
from psycopg import sql

from pennytrack_hosted.database import encrypted

LIST_SETTING = "PENNYTRACK_LIST_DATABASE_URL"
MAIN_SETTING = "PENNYTRACK_MIGRATION_DATABASE_URL"
PASSWORD_SETTING = "PENNYTRACK_NEW_LIST_PASSWORD"
LOGIN, OWNER = "pennytrack_recorder", "pennytrack_list_owner"
SHORTEST_PASSWORD = 24
# Longer than any backup is kept, which is 30 days.
KEPT_FOR = "interval '90 days'"

# The same check as in migration 0002: a role that is already there must have no special
# powers. One made in Neon's console would have them.
MAKE_ROLE = """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
            CREATE ROLE {role} NOLOGIN;
        ELSIF EXISTS (
            SELECT FROM pg_roles WHERE rolname = '{role}'
            AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                 OR rolreplication)
        ) OR EXISTS (
            SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
            WHERE r.rolname = '{role}'
        ) THEN
            RAISE EXCEPTION 'The role {role} has too much power.';
        END IF;
    END $$
"""
# Noting an account once more renews its time. Each new one clears away old ones.
REMEMBER = "pennytrack.remember_deleted_account(uuid)"
SET_UP = (
    MAKE_ROLE.format(role=LOGIN),
    MAKE_ROLE.format(role=OWNER),
    f"GRANT {OWNER} TO CURRENT_USER WITH INHERIT TRUE, SET TRUE",
    "CREATE SCHEMA IF NOT EXISTS pennytrack",
    f"GRANT USAGE, CREATE ON SCHEMA pennytrack TO {OWNER}",
    f"SET LOCAL ROLE {OWNER}",
    """
    CREATE TABLE IF NOT EXISTS pennytrack.deleted_accounts (
        account_id uuid PRIMARY KEY,
        deleted_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    f"""
    CREATE OR REPLACE FUNCTION pennytrack.remember_deleted_account(the_account uuid)
    RETURNS void LANGUAGE sql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DELETE FROM pennytrack.deleted_accounts
            WHERE deleted_at <= now() - {KEPT_FOR};
        INSERT INTO pennytrack.deleted_accounts (account_id) VALUES (the_account)
            ON CONFLICT (account_id) DO UPDATE SET deleted_at = now();
    $$
    """,
    f"REVOKE ALL ON FUNCTION {REMEMBER} FROM PUBLIC",
    f"GRANT EXECUTE ON FUNCTION {REMEMBER} TO {LOGIN}",
    "RESET ROLE",
    f"REVOKE CREATE ON SCHEMA pennytrack FROM {OWNER}",
    f"GRANT USAGE ON SCHEMA pennytrack TO {LOGIN}",
)
_CLEAR = f"""
    DELETE FROM pennytrack.deleted_accounts WHERE deleted_at <= now() - {KEPT_FOR}
"""
_SHOW = """
    SELECT account_id, deleted_at FROM pennytrack.deleted_accounts
    ORDER BY deleted_at, account_id
"""
# Listed accounts that the main database has, and whether they were used after the
# deletion. Then it cannot have worked: the last step failed, and its member went on.
# A minute allows for two servers whose clocks differ a little.
_FOUND = """
    SELECT a.id, EXISTS (
        SELECT FROM pennytrack.security_events e WHERE e.account_id = a.id
        AND e.happened_at > d.deleted_at + interval '1 minute'
    ) OR EXISTS (
        SELECT FROM pennytrack.sessions s WHERE s.account_id = a.id
        AND s.last_used_at > d.deleted_at + interval '1 minute'
    )
    FROM unnest(%s::uuid[], %s::timestamptz[]) AS d (account_id, deleted_at)
    JOIN pennytrack.accounts a ON a.id = d.account_id ORDER BY a.id
"""
_DELETE = "DELETE FROM pennytrack.accounts WHERE id = ANY (%s) RETURNING id"
_NOTE = """
    INSERT INTO pennytrack.security_events (account_id, kind)
    SELECT unnest(%s::uuid[]), 'account_deleted'
"""


class ListProblem(Exception):
    """Raised with a message for the operator when nothing should be done."""


def connect(environment: Mapping[str, str], setting: str, name: str) -> Callable:
    """Return a way to open one of the two databases. It may ask for the address."""
    url = environment.get(setting, "").strip() or getpass.getpass(
        f"Address of the {name} (not shown): "
    )
    address = encrypted(url.strip())
    return lambda: psycopg.connect(address, connect_timeout=15)


def set_up(environment: Mapping[str, str]) -> None:
    """Make the table and the login, or only give the login a new password."""
    open_list = connect(environment, LIST_SETTING, "list's database")
    password = environment.get(PASSWORD_SETTING, "").strip() or getpass.getpass(
        f"New password for {LOGIN} (not shown): "
    )
    if len(password) < SHORTEST_PASSWORD:
        raise ListProblem(
            f"A password needs at least {SHORTEST_PASSWORD} characters. "
            "Nothing was changed."
        )
    with open_list() as connection:
        row = connection.execute("SELECT to_regclass('pennytrack.accounts')").fetchone()
        if row != (None,):
            raise ListProblem("That is the main database. Nothing was changed.")
        for statement in SET_UP:
            connection.execute(statement)
        connection.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(LOGIN), sql.Literal(password)
            )
        )
    print("DONE: the list of deleted accounts is ready.")


def show(environment: Mapping[str, str]) -> None:
    """Show the list. Its IDs lead to nobody."""
    with connect(environment, LIST_SETTING, "list's database")() as connection:
        connection.execute(_CLEAR)
        rows = connection.execute(_SHOW).fetchall()
    for account, deleted_at in rows:
        print(f"  {deleted_at:%Y-%m-%d %H:%M %Z}  {account}")
    print(f"DONE: {len(rows)} on the list. Each is kept for 90 days.")


def again(environment: Mapping[str, str]) -> None:
    """Delete the accounts on the list from a main database that was restored."""
    open_list = connect(environment, LIST_SETTING, "list's database")
    open_main = connect(environment, MAIN_SETTING, "main database")
    with open_list() as connection:
        listed = connection.execute(_SHOW).fetchall()
    with open_main() as connection:
        # An error is better than an account that a rule hides and that stays.
        connection.execute("SET row_security = off")
        found = connection.execute(
            _FOUND, [[row[0] for row in listed], [row[1] for row in listed]]
        ).fetchall()
        back = [account for account, used in found if not used]
        used = [account for account, used in found if used]
        print(f"{len(listed)} on the list, {len(found)} of them in the main database.")
        for account in used:
            print(f"  KEPT  {account} was used after that, so it was never deleted.")
        if not back:
            print("DONE: there is nothing to delete again.")
            return
        print(f"This deletes {len(back)} of them for good, with everything in them.")
        try:
            answer = input("Type delete to continue: ").strip()
        except EOFError:
            answer = ""
        if answer != "delete":
            raise ListProblem("You did not type delete. Nothing was changed.")
        gone = connection.execute(_DELETE, [back]).fetchall()
        if len(gone) != len(back):
            raise ListProblem(
                "Not every account could be deleted. Nothing was changed."
            )
        connection.execute(_NOTE, [back])
    print(f"DONE: {len(gone)} deleted again.")


COMMANDS = {"set-up": set_up, "show": show, "again": again}


def main(
    argv: Sequence[str] | None = None, environment: Mapping[str, str] = os.environ
) -> int:
    """Run one command. Return 0 if it worked."""
    parser = argparse.ArgumentParser(description="Keep the list of deleted accounts.")
    parser.add_argument("command", choices=tuple(COMMANDS))
    command = parser.parse_args(argv).command
    try:
        COMMANDS[command](environment)
    except ListProblem as problem:
        print(f"STOP: {problem}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        # The error's own text can show the address, so only its kind is named.
        print(f"STOP: the database said no ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
