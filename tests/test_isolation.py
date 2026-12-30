"""One account attacks another, in every table and in every way (NFR-28).

``test_row_level_security.py`` checks the rules. Here one member tries to get
at another one's rows. The same attacks run again with the rules switched off,
where they must succeed: an attack that could never work proves nothing.
"""

import logging
import random
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import BACKUP_PASSWORD, add_account
from flask import abort
from made_up import add_accounts, add_sign_in_rows
from postgres import as_operator, signed_in_as
from psycopg import sql
from test_hosted_expenses import EXPENSE, Member, build

from pennytrack.repository import StorageError
from pennytrack.web.context import repository
from pennytrack_hosted.request_database import use_account

NOT_PRIVATE = {"schema_version"}
# The website has no right to these at all (test_sign_in_database.py).
NO_ACCESS = {"invitations", "sessions", "refused_strangers"}
# One row for each account, so nothing can be added or moved.
ONE_ROW = {"accounts", "google_identities", "import_previews"}


def expense(number: int) -> dict[str, object]:
    fields = {"date": "2026-12-10", "amount_cents": 100, "category": "Food"}
    return {"number": number, "description": f"Made-up {number}", **fields}


def budget(number: int) -> dict[str, object]:
    day = f"2026-{number:02d}-01"
    return {"category": "Food", "effective_from": day, "amount_cents": 100}


def identity(number: int) -> dict[str, object]:
    return {"google_id": f"10{number}", "email": f"member-{number}@example.com"}


def draft(number: int) -> dict[str, object]:
    ends = "2100-01-01"
    row = {"file_name": "made-up.csv", "content": b"x", "new_rows": 1}
    return {**row, "code": f"{number:032}", "duplicate_rows": [], "expires_at": ends}


# For every table: how to make its row number n, and a harmless change.
# A new table needs a line here, or the first test fails.
TABLES: dict[str, tuple[Callable[[int], dict[str, object]], str, object]] = {
    "accounts": (lambda n: {}, "created_at", "2020-01-01"),
    "expenses": (expense, "description", "Changed"),
    "categories": (lambda n: {"name": f"Made-up {n}"}, "name", "Changed"),
    "budget_changes": (budget, "amount_cents", 999),
    "settings": (lambda n: {"key": f"made-up {n}", "value": "x"}, "value", "Changed"),
    "google_identities": (identity, "email", "changed@example.com"),
    "import_previews": (draft, "file_name", "Changed"),
    "daily_uses": (lambda n: {"kind": "file"}, "kind", "export"),
    "security_events": (lambda n: {"kind": "exported"}, "kind", "signed_in"),
}


def key_of(table: str) -> str:
    """Return the column that says whose row it is."""
    return "id" if table == "accounts" else "account_id"


def insert(table: str, account: uuid.UUID, number: int) -> tuple[sql.Composed, list]:
    row = {key_of(table): account, **TABLES[table][0](number)}
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier("pennytrack", table),
        sql.SQL(", ").join(map(sql.Identifier, row)),
        sql.SQL(", ").join(sql.Placeholder() * len(row)),
    )
    return query, list(row.values())


def attacks(
    table: str, mine: uuid.UUID, victim: uuid.UUID
) -> dict[str, tuple[sql.Composed, list]]:
    """Return every way to get at the victim's rows of one table."""
    _, column, value = TABLES[table]
    names = {
        "table": sql.Identifier("pennytrack", table),
        "key": sql.Identifier(key_of(table)),
        "column": sql.Identifier(column),
    }

    def query(text: str) -> sql.Composed:
        return sql.SQL(text).format(**names)

    ways = {
        "read": (query("SELECT * FROM {table} WHERE {key} = %s"), [victim]),
        "read all": (query("SELECT * FROM {table} WHERE {key} <> %s"), [mine]),
        "change": (
            query("UPDATE {table} SET {column} = %s WHERE {key} = %s"),
            [value, victim],
        ),
        "delete": (query("DELETE FROM {table} WHERE {key} = %s"), [victim]),
        # Row-level security does not apply to this one. Only missing rights stop it.
        "empty": (query("TRUNCATE {table} CASCADE"), []),
    }
    if table not in ONE_ROW:
        move = query("UPDATE {table} SET {key} = %s WHERE {key} = %s")
        ways["take"] = (move, [mine, victim])
        ways["give"] = (move, [victim, mine])
        ways["add"] = insert(table, victim, 3)
    return ways


def successes(
    app: psycopg.Connection,
    table: str,
    account: uuid.UUID | None,
    mine: uuid.UUID,
    victim: uuid.UUID,
) -> set[str]:
    """Try every attack, undo it, and return the names of those that worked."""
    worked = set()
    for name, (query, values) in attacks(table, mine, victim).items():
        try:
            with app.transaction(force_rollback=True):
                if account is not None:
                    use_account(app, account)
                # TRUNCATE counts no rows and says -1.
                if app.execute(query, values).rowcount != 0:
                    worked.add(name)
        except psycopg.errors.InsufficientPrivilege:
            pass
    return worked


@pytest.fixture
def two(hosted_database: str) -> tuple[uuid.UUID, uuid.UUID]:
    """An attacker and a victim, each with a row of their own in every table."""
    mine, victim = add_account(hosted_database), add_account(hosted_database)
    with psycopg.connect(as_operator(hosted_database)) as operator:
        for table in TABLES.keys() - {"accounts"}:
            operator.execute(*insert(table, mine, 1))
            operator.execute(*insert(table, victim, 2))
    return mine, victim


@pytest.fixture
def app(hosted_database: str) -> Iterator[psycopg.Connection]:
    """A connection with the website's restricted login."""
    with psycopg.connect(hosted_database, autocommit=True) as connection:
        yield connection


def test_every_private_table_is_attacked(hosted_database: str) -> None:
    with psycopg.connect(as_operator(hosted_database)) as operator:
        found = operator.execute(
            "SELECT relname FROM pg_class WHERE relkind IN ('r', 'p', 'v', 'm', 'f') "
            "AND relnamespace = 'pennytrack'::regnamespace"
        ).fetchall()
    assert {name for (name,) in found} == TABLES.keys() | NOT_PRIVATE | NO_ACCESS


@pytest.mark.parametrize("table", TABLES)
def test_no_attack_works(
    app: psycopg.Connection, two: tuple[uuid.UUID, uuid.UUID], table: str
) -> None:
    mine, victim = two
    assert successes(app, table, mine, mine, victim) == set()
    # Nor does it without an account, for either of them.
    assert successes(app, table, None, mine, victim) == set()
    assert successes(app, table, None, victim, mine) == set()


@pytest.mark.parametrize("table", TABLES)
def test_every_attack_works_without_the_rules(
    app: psycopg.Connection,
    two: tuple[uuid.UUID, uuid.UUID],
    hosted_database: str,
    table: str,
) -> None:
    mine, victim = two
    name = sql.Identifier("pennytrack", table)
    with psycopg.connect(as_operator(hosted_database)) as operator:
        operator.execute(
            sql.SQL("ALTER TABLE {} DISABLE ROW LEVEL SECURITY").format(name)
        )
        operator.execute(
            "GRANT ALL ON ALL TABLES IN SCHEMA pennytrack TO pennytrack_app"
        )
    assert successes(app, table, mine, mine, victim) == set(attacks(table, *two))


def test_add_or_update_cannot_reach_another_account(
    app: psycopg.Connection, two: tuple[uuid.UUID, uuid.UUID]
) -> None:
    mine, victim = two
    for query in (
        "INSERT INTO pennytrack.settings VALUES (%s, 'made-up 2', 'Changed') "
        "ON CONFLICT (account_id, key) DO UPDATE SET value = excluded.value",
        "MERGE INTO pennytrack.settings s USING (SELECT %s::uuid AS id) x "
        "ON s.account_id = x.id WHEN MATCHED THEN UPDATE SET value = 'Changed' "
        "WHEN NOT MATCHED THEN INSERT VALUES (x.id, 'made-up 2', 'Changed')",
    ):
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            app.transaction(),
        ):
            use_account(app, mine)
            app.execute(query, [victim])


def test_nothing_is_given_away_about_other_accounts(
    app: psycopg.Connection, two: tuple[uuid.UUID, uuid.UUID], hosted_database: str
) -> None:
    mine, victim = two
    with psycopg.connect(as_operator(hosted_database), autocommit=True) as operator:
        operator.execute("ANALYZE")
        described = "SELECT count(*) FROM pg_stats WHERE tablename = 'expenses'"
        assert operator.execute(described).fetchone() != (0,)
    with app.transaction():
        use_account(app, mine)
        # Postgres's notes about what a table holds.
        assert app.execute(described).fetchone() == (0,)
        # Dividing by zero for every row of the victim, if one were looked at.
        trick = (
            "SELECT count(*) FROM pennytrack.expenses "
            "WHERE 1 / (CASE WHEN account_id = %s THEN 0 ELSE 1 END) = 1"
        )
        assert app.execute(trick, [victim]).fetchone() == (1,)
        # What a member looks for is not in the text that other requests see.
        app.execute("SELECT %s::text", ["made-up secret"])
        with psycopg.connect(hosted_database) as other:
            seen = other.execute("SELECT query FROM pg_stat_activity").fetchall()
    assert any("SELECT $1::text" in (text or "") for (text,) in seen)
    assert "made-up secret" not in str(seen)


def test_an_account_that_is_no_id_is_an_error(app: psycopg.Connection) -> None:
    app.execute("SELECT set_config('pennytrack.account_id', 'nonsense', false)")
    with pytest.raises(psycopg.errors.InvalidTextRepresentation):
        app.execute("SELECT count(*) FROM pennytrack.expenses")


def test_the_backup_login_gets_every_row(hosted_database: str) -> None:
    with psycopg.connect(as_operator(hosted_database)) as operator:
        add_sign_in_rows(operator, add_accounts(operator, (300, 200)))

    def everything(address: str) -> dict[str, list[str]]:
        found = {}
        with psycopg.connect(address) as connection:
            for table in (*TABLES, *NOT_PRIVATE, *NO_ACCESS):
                query = sql.SQL("SELECT t::text FROM {} t ORDER BY 1").format(
                    sql.Identifier("pennytrack", table)
                )
                found[table] = [text for (text,) in connection.execute(query)]
        return found

    backup = signed_in_as(hosted_database, "pennytrack_backup", BACKUP_PASSWORD)
    saved = everything(backup)
    assert saved == everything(as_operator(hosted_database))
    assert len(saved["expenses"]) == 500
    assert all(saved.values())


# Many members at once

PEOPLE = 12
REQUESTS = 60
TROUBLE = ("/crash", "/refused", "/cancelled", "/lost")


def test_many_members_at_once_only_get_their_own(hosted_database: str) -> None:
    """720 requests share 4 connections, and many end badly on purpose."""
    site, database = build(hosted_database)
    site.config["PROPAGATE_EXCEPTIONS"] = False
    site.logger.setLevel(logging.CRITICAL + 1)

    def crash() -> None:
        repository().save_setting("made-up", "lost")
        raise RuntimeError("A made-up crash.")

    def refused() -> None:
        repository().save_setting("made-up", "lost")
        abort(418)

    def cancelled() -> None:
        repository().save_setting("made-up", "lost")
        run_badly("SET LOCAL statement_timeout = 10", "SELECT pg_sleep(5)")

    def lost() -> None:
        repository().save_setting("made-up", "lost")
        run_badly("SELECT pg_terminate_backend(pg_backend_pid())")

    def run_badly(*queries: str) -> None:
        try:
            for query in queries:
                repository()._connection.execute(query)
        except psycopg.Error:
            raise StorageError("A made-up problem.") from None

    # They save a setting first, so each needs a request that may change things.
    for path, view in zip(TROUBLE, (crash, refused, cancelled, lost), strict=True):
        site.add_url_rule(path, path[1:], view, methods=["POST"])
    accounts = [add_account(hosted_database) for _ in range(PEOPLE)]

    def use_the_website(place: int) -> list[int]:
        rng, member = random.Random(place), Member(site, accounts[place])
        name, added, codes = f"Made-up {place}:", 0, []
        for _ in range(REQUESTS):
            chance = rng.random()
            if chance < 0.35:
                body = {**EXPENSE, "description": f"{name} {added}"}
                reply = member.api("POST", "/api/expenses", json=body)
                added += reply.status_code == 201
            elif chance < 0.5:
                reply = member.send(rng.choice(TROUBLE))
                assert reply.status_code >= 400
            else:
                reply = member.api("GET", "/api/expenses")
                assert reply.status_code == 200
                found = reply.get_json()
                assert found["total"] == added
                for item in found["expenses"]:
                    assert item["description"].startswith(name)
            codes.append(reply.status_code)
        return codes

    with ThreadPoolExecutor(PEOPLE) as people:
        codes = [
            code for some in people.map(use_the_website, range(PEOPLE)) for code in some
        ]
    assert len(codes) == PEOPLE * REQUESTS
    assert {200, 201, 418, 500, 503} == set(codes)
    # No connection that goes back remembers whose it was.
    for _ in range(8):
        with database._pool.connection() as connection:
            row = connection.execute(
                "SELECT nullif(current_setting('pennytrack.account_id', true), ''), "
                "(SELECT count(*) FROM pennytrack.expenses)"
            ).fetchone()
            assert row == (None, 0)
    database.close()
    # And nothing that ended badly was saved.
    with psycopg.connect(as_operator(hosted_database)) as operator:
        kept = operator.execute("SELECT count(*) FROM pennytrack.settings").fetchone()
        saved = operator.execute("SELECT count(*) FROM pennytrack.expenses").fetchone()
    assert kept == (0,)
    assert saved == (codes.count(201),)
