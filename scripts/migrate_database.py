"""Change the hosted edition's Postgres database, one version at a time.

This is for the operator and the tests. The website never runs it, and its
image does not contain it (ADR 0037).

Usage:
    python scripts/migrate_database.py status
    python scripts/migrate_database.py forward
    python scripts/migrate_database.py back
    python scripts/migrate_database.py logins

``logins`` sets the passwords of the website's login and the backup login.

It takes the database's address from PENNYTRACK_MIGRATION_DATABASE_URL, or
asks for it without showing what is typed. Never put the address in the
command itself, because the Terminal remembers commands. The login must be the
operator's, never the website's, and the address must be the direct one, not
one that goes through a connection pool.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import conninfo, sql
from sqlalchemy import Connection, create_engine, pool, text
from sqlalchemy.exc import DBAPIError

from pennytrack_hosted.database import encrypted

URL_SETTING = "PENNYTRACK_MIGRATION_DATABASE_URL"
MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
SCHEMA = "pennytrack"
# Any fixed number will do. Two programs that ask for the same one take turns.
LOCK_NUMBER = 7_326_694_001
# Give up instead of waiting for ever for the website or another migration.
WAIT_FOR_LOCK = "30s"


# The logins, and where their new passwords can come from. Otherwise the command
# asks. Nothing typed is shown.
LOGINS = {
    "pennytrack_app": "PENNYTRACK_NEW_APP_PASSWORD",
    "pennytrack_backup": "PENNYTRACK_NEW_BACKUP_PASSWORD",
}
SHORTEST_PASSWORD = 24


class MigrationProblem(Exception):
    """Raised with a message for the operator when nothing should go on."""


def scripts() -> ScriptDirectory:
    """Return the migrations in the project."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("path_separator", "os")
    return ScriptDirectory.from_config(config)


def newest_version() -> str:
    """Return the version of the newest migration."""
    head = scripts().get_current_head()
    assert head is not None, "There are no migrations."
    return head


def database_name(url: str) -> str:
    """Return the name of the database that ``url`` leads to."""
    return str(conninfo.conninfo_to_dict(url).get("dbname") or "")


def stored_version(url: str) -> str | None:
    """Return the version the database has, or None if it has none."""
    with psycopg.connect(url, connect_timeout=15) as connection:
        found = connection.execute(
            "SELECT to_regclass('pennytrack.schema_version')"
        ).fetchone()
        if found == (None,):
            return None
        row = connection.execute(
            "SELECT version_num FROM pennytrack.schema_version"
        ).fetchone()
    return None if row is None else str(row[0])


def run(url: str, step: Callable[[Config], None]) -> None:
    """Run an Alembic command on the database, taking turns with others."""
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: psycopg.connect(url, connect_timeout=15),
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        prepare(connection)
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS))
        config.set_main_option("path_separator", "os")
        config.attributes["connection"] = connection
        step(config)
        connection.commit()


def prepare(connection: Connection) -> None:
    """Take this program's turn, and make the schema if it is missing."""
    connection.execute(text(f"SET lock_timeout = '{WAIT_FOR_LOCK}'"))
    connection.execute(text(f"SELECT pg_advisory_lock({LOCK_NUMBER})"))
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
    connection.commit()


def forward(url: str, target: str = "head") -> None:
    """Bring the database to ``target``, by default the newest version."""
    run(url, lambda config: command.upgrade(config, target))


def back(url: str) -> None:
    """Take the database back by one version."""
    run(url, lambda config: command.downgrade(config, "-1"))


def losses(url: str, version: str) -> list[str]:
    """Say what going back from ``version`` deletes, with its present size."""
    module = scripts().get_revision(version).module
    lines = []
    with psycopg.connect(url, connect_timeout=15) as connection:
        # An error is better than a count that leaves out what a rule hides.
        connection.execute("SET row_security = off")
        for table in module.DELETED_BY_GOING_BACK:
            name = sql.Identifier(SCHEMA, table)
            row = connection.execute(
                sql.SQL("SELECT count(*) FROM {}").format(name)
            ).fetchone()
            assert row is not None
            lines.append(f"  - {table}: {row[0]:,} rows")
    return lines


def ask(question: str, wanted: str) -> None:
    """Go on only if the operator types ``wanted``."""
    if input(question).strip() != wanted:
        raise MigrationProblem("That is not the name. Nothing was changed.")


def do_status(url: str) -> None:
    """Show the version the database has and the newest one."""
    now, newest = stored_version(url), newest_version()
    print(f"The database is at version {now or 'none'}. The newest is {newest}.")


def do_forward(url: str, *, sure: bool) -> None:
    """Bring the database to the newest version, after a question."""
    now, newest = stored_version(url), newest_version()
    if now == newest:
        print(f"The database is already at the newest version, {newest}.")
        return
    name = database_name(url)
    print(f"This changes the database {name} from {now or 'none'} to {newest}.")
    if not sure:
        print("Make a backup first if it holds anything you want to keep.")
        ask("Type the database's name to continue: ", name)
    forward(url)
    print(f"DONE: the database is at version {stored_version(url)}.")


def do_back(url: str) -> None:
    """Take the database back by one version. This always asks."""
    now = stored_version(url)
    if now is None:
        raise MigrationProblem("The database has no version to go back from.")
    name = database_name(url)
    print(f"Going back from version {now} deletes this from the database {name}:")
    print("\n".join(losses(url, now)) or "  - nothing")
    print("It cannot be undone without a backup.")
    ask("Type the database's name to continue: ", name)
    back(url)
    print(f"DONE: the database is at version {stored_version(url) or 'none'}.")


def do_logins(url: str, environment: Mapping[str, str]) -> None:
    """Give the restricted logins their passwords."""
    chosen = {}
    for role, setting in LOGINS.items():
        password = environment.get(setting, "").strip() or getpass.getpass(
            f"New password for {role} (not shown, empty to skip): "
        )
        if password and len(password) < SHORTEST_PASSWORD:
            raise MigrationProblem(
                f"A password needs at least {SHORTEST_PASSWORD} characters. "
                "Nothing was changed."
            )
        if password:
            chosen[role] = password
    with psycopg.connect(url, connect_timeout=15) as connection:
        for role, password in chosen.items():
            # Neon accepts passwords only as they are, not already scrambled.
            connection.execute(
                sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
    print(f"DONE: new passwords for {', '.join(chosen) or 'no login'}.")


def main(
    argv: Sequence[str] | None = None, environment: Mapping[str, str] = os.environ
) -> int:
    """Run one command. Return 0 if it worked."""
    parser = argparse.ArgumentParser(description="Change the hosted database.")
    parser.add_argument("command", choices=("status", "forward", "back", "logins"))
    parser.add_argument(
        "--yes",
        action="store_true",
        help="do not ask before going forward (for throwaway databases)",
    )
    options = parser.parse_args(argv)
    url = environment.get(URL_SETTING, "").strip()
    try:
        url = url or getpass.getpass("Database address (not shown): ").strip()
        if not database_name(url):
            raise MigrationProblem("The address names no database.")
        url = encrypted(url)
        if options.command == "status":
            do_status(url)
        elif options.command == "forward":
            do_forward(url, sure=options.yes)
        elif options.command == "back":
            do_back(url)
        else:
            do_logins(url, environment)
    except MigrationProblem as problem:
        print(f"STOP: {problem}", file=sys.stderr)
        return 1
    except (psycopg.Error, DBAPIError) as error:
        # The error's own text can show the address, so only its kind is named.
        cause = getattr(error, "orig", None) or error
        print(f"STOP: the database said no ({type(cause).__name__}).", file=sys.stderr)
        print("The step that failed changed nothing.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
