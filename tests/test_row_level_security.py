"""Postgres itself keeps accounts apart (ADR 0035, NFR-27).

These tests use the website's login and forget every filter on purpose.
"""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from conftest import BACKUP_PASSWORD
from made_up import add_accounts, add_sign_in_rows
from postgres import as_operator, signed_in_as
from psycopg import sql
from test_migrations_postgres import TOOL, VERSIONS

from pennytrack_hosted.request_database import use_account

# Tables without anybody's data. Everything else needs rules.
NOT_PRIVATE = {"schema_version"}
OWN_ROWS = (
    "accounts",
    "expenses",
    "categories",
    "budget_changes",
    "settings",
    "google_identities",
    "import_previews",
    "daily_uses",
    "security_events",
)
# The website has no right to these at all, not even for its own account.
NO_ACCESS = ("invitations", "sessions", "refused_strangers")
PRIVATE = (*OWN_ROWS, *NO_ACCESS)
SIGN_IN = "pennytrack_signin"
CLEANER = "pennytrack_cleaner"
APP = "pennytrack_app"
REFUSED = psycopg.errors.InsufficientPrivilege


@pytest.fixture
def accounts(hosted_database: str) -> list[uuid.UUID]:
    """Two accounts with made-up data."""
    with psycopg.connect(as_operator(hosted_database)) as operator:
        return add_accounts(operator, (30, 20))


@pytest.fixture
def app(hosted_database: str, accounts: list[uuid.UUID]) -> Iterator:
    """The website's connection. Every ``with app.transaction()`` is a request."""
    with psycopg.connect(hosted_database, autocommit=True) as connection:
        yield connection


def table(name: str) -> sql.Identifier:
    return sql.Identifier("pennytrack", name)


def count(connection: psycopg.Connection, name: str) -> int:
    query = sql.SQL("SELECT count(*) FROM {}").format(table(name))
    row = connection.execute(query).fetchone()
    assert row is not None
    return row[0]


def test_every_table_has_its_rules(hosted_database: str) -> None:
    with psycopg.connect(as_operator(hosted_database)) as operator:
        tables = operator.execute(
            "SELECT relname, relrowsecurity AND relforcerowsecurity, "
            "relowner::regrole::text FROM pg_class "
            "WHERE relnamespace = 'pennytrack'::regnamespace AND relkind IN ('r', 'p')"
        ).fetchall()
        rules = operator.execute(
            "SELECT tablename, unnest(roles)::text, cmd, qual FROM pg_policies "
            "WHERE schemaname = 'pennytrack'"
        ).fetchall()
    assert {name for name, _, _ in tables} == {*PRIVATE, *NOT_PRIVATE}
    for name, bound, owner in tables:
        assert owner == "pennytrack_owner", name
        if name in NOT_PRIVATE:
            continue
        assert bound, f"{name} has no row-level security."
        assert (name, "pennytrack_backup", "SELECT", "true") in rules, name
        mine = [qual for t, role, _, qual in rules if (t, role) == (name, APP)]
        if name in NO_ACCESS:
            assert not mine, name
            continue
        assert mine and all("account_id" in qual for qual in mine), name
    roles = {APP, "pennytrack_backup", SIGN_IN, CLEANER}
    assert {role for _, role, _, _ in rules} == roles
    # Clearing away reaches four tables, and only what has expired.
    assert {(t, qual) for t, role, _, qual in rules if role == CLEANER} == {
        ("import_previews", "(expires_at <= now())"),
        ("daily_uses", "(used_at <= (now() - '24:00:00'::interval))"),
        ("security_events", "(happened_at <= (now() - '90 days'::interval))"),
        (
            "refused_strangers",
            "(day <= (((now() AT TIME ZONE 'UTC'::text))::date - 90))",
        ),
    }
    # Signing in reaches six tables and no expense.
    assert {t for t, role, _, _ in rules if role == SIGN_IN} == {
        "accounts",
        "google_identities",
        "invitations",
        "sessions",
        "security_events",
        "refused_strangers",
    }


@pytest.mark.parametrize("name", OWN_ROWS)
def test_without_an_account_there_is_nothing(
    app: psycopg.Connection, name: str
) -> None:
    assert count(app, name) == 0


def test_without_an_account_nothing_can_be_added(
    app: psycopg.Connection, accounts: list[uuid.UUID]
) -> None:
    with pytest.raises(REFUSED, match="row-level security"):
        app.execute(
            "INSERT INTO pennytrack.settings VALUES (%s, 'made-up', 'x')", accounts[:1]
        )


def test_a_forgotten_filter_shows_and_changes_one_account(
    app: psycopg.Connection, accounts: list[uuid.UUID], hosted_database: str
) -> None:
    with app.transaction():
        use_account(app, accounts[0])
        assert count(app, "accounts") == 1
        assert count(app, "expenses") == 30
        changed = app.execute("UPDATE pennytrack.expenses SET description = 'Mine'")
        assert changed.rowcount == 30
        deleted = app.execute("DELETE FROM pennytrack.expenses WHERE number > 10")
        assert deleted.rowcount == 20
    with psycopg.connect(as_operator(hosted_database)) as operator:
        rows = operator.execute(
            "SELECT account_id, count(*), count(*) FILTER (WHERE description = 'Mine') "
            "FROM pennytrack.expenses GROUP BY 1"
        ).fetchall()
    assert set(rows) == {(accounts[0], 10, 10), (accounts[1], 20, 0)}


@pytest.mark.parametrize(
    "query",
    [
        "INSERT INTO pennytrack.settings VALUES (%s, 'made-up', 'x')",
        "INSERT INTO pennytrack.categories (account_id, name) VALUES (%s, 'x')",
        "UPDATE pennytrack.expenses SET account_id = %s, number = number + 100",
        "UPDATE pennytrack.accounts SET id = %s",
    ],
)
def test_nothing_can_be_written_into_another_account(
    app: psycopg.Connection, accounts: list[uuid.UUID], query: str
) -> None:
    with pytest.raises(REFUSED, match="row-level security"), app.transaction():
        use_account(app, accounts[0])
        app.execute(query, accounts[1:])


def test_the_account_is_forgotten_after_the_transaction(
    app: psycopg.Connection, accounts: list[uuid.UUID]
) -> None:
    with app.transaction():
        use_account(app, accounts[0])
        assert count(app, "expenses") == 30
    assert count(app, "expenses") == 0


def test_the_account_can_be_locked_but_not_changed(
    app: psycopg.Connection, accounts: list[uuid.UUID]
) -> None:
    lock = "SELECT id FROM pennytrack.accounts FOR NO KEY UPDATE"
    with app.transaction():
        use_account(app, accounts[0])
        assert app.execute(lock).fetchall() == [(accounts[0],)]
    with pytest.raises(REFUSED), app.transaction():
        use_account(app, accounts[0])
        app.execute("UPDATE pennytrack.accounts SET id = id")


@pytest.mark.parametrize(
    "query",
    [
        "ALTER TABLE pennytrack.expenses DISABLE ROW LEVEL SECURITY",
        "DROP POLICY own_rows ON pennytrack.expenses",
        "SET ROLE pennytrack_owner",
        "SET ROLE pennytrack_backup",
        "SET ROLE pennytrack_signin",
        "SET ROLE pennytrack_cleaner",
        "ALTER ROLE pennytrack_app BYPASSRLS",
        "TRUNCATE pennytrack.expenses",
        "CREATE TABLE pennytrack.more ()",
        "INSERT INTO pennytrack.accounts DEFAULT VALUES",
        "DELETE FROM pennytrack.accounts",
        "DELETE FROM pennytrack.settings",
        "UPDATE pennytrack.schema_version SET version_num = '9999'",
    ],
)
def test_the_website_s_login_cannot_change_the_rules(
    app: psycopg.Connection, accounts: list[uuid.UUID], query: str
) -> None:
    with pytest.raises(REFUSED), app.transaction():
        use_account(app, accounts[0])
        app.execute(query)


def test_switching_the_rules_off_is_an_error(app: psycopg.Connection) -> None:
    app.execute("SET row_security = off")
    with pytest.raises(REFUSED):
        count(app, "expenses")


def test_the_backup_login_reads_everything_and_changes_nothing(
    hosted_database: str, accounts: list[uuid.UUID]
) -> None:
    address = signed_in_as(hosted_database, "pennytrack_backup", BACKUP_PASSWORD)
    everything = {"accounts": 2, "expenses": 50, "categories": 4}
    everything |= {"budget_changes": 6, "settings": 2}
    everything |= {"google_identities": 2, "invitations": 1, "sessions": 2}
    everything |= {"import_previews": 2, "daily_uses": 2}
    everything |= {"security_events": 2, "refused_strangers": 1}
    with psycopg.connect(as_operator(hosted_database)) as operator:
        add_sign_in_rows(operator, accounts)
    with psycopg.connect(address, autocommit=True) as backup:
        assert {name: count(backup, name) for name in PRIVATE} == everything
        for query in (
            "DELETE FROM pennytrack.settings",
            "UPDATE pennytrack.expenses SET description = 'x'",
            "INSERT INTO pennytrack.accounts DEFAULT VALUES",
            "SET ROLE pennytrack_owner",
        ):
            with pytest.raises(REFUSED):
                backup.execute(query)


# The operator


@pytest.fixture
def limited_operator(postgres_database: str, migrated_template: str) -> Iterator[str]:
    """An administrator like Neon's: it may do a lot, but not everything."""
    name, password = f"pennytrack_test_{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    role = sql.Identifier(name)
    database = sql.Identifier(TOOL.database_name(postgres_database))
    with psycopg.connect(postgres_database, autocommit=True) as server:
        server.execute(
            sql.SQL("CREATE ROLE {} LOGIN CREATEROLE BYPASSRLS PASSWORD {}").format(
                role, password
            )
        )
        server.execute(sql.SQL("ALTER DATABASE {} OWNER TO {}").format(database, role))
        # On its own server it would have made these itself.
        server.execute(
            sql.SQL(
                "GRANT pennytrack_owner, pennytrack_app, pennytrack_backup, "
                "pennytrack_signin, pennytrack_cleaner TO {} "
                "WITH ADMIN OPTION, INHERIT FALSE, SET FALSE"
            ).format(role)
        )
        yield signed_in_as(postgres_database, name, password)
        server.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO CURRENT_USER").format(database)
        )
        server.execute(sql.SQL("DROP OWNED BY {} CASCADE").format(role))
        server.execute(sql.SQL("DROP ROLE {}").format(role))


def test_an_operator_with_limited_powers_can_do_everything(
    limited_operator: str, capsys: pytest.CaptureFixture[str]
) -> None:
    TOOL.forward(limited_operator)
    with psycopg.connect(limited_operator) as operator:
        add_accounts(operator, (5,))
    assert TOOL.losses(limited_operator, "0001")[0] == "  - expenses: 5 rows"
    for version in reversed(VERSIONS[:-1]):
        TOOL.back(limited_operator)
        assert TOOL.stored_version(limited_operator) == version
    TOOL.forward(limited_operator)
    for _ in VERSIONS:
        TOOL.back(limited_operator)
    assert TOOL.stored_version(limited_operator) is None


@pytest.mark.parametrize(
    ("role", "power", "before"),
    [
        ("pennytrack_backup", "BYPASSRLS", "0001"),
        (SIGN_IN, "BYPASSRLS", "0002"),
        (SIGN_IN, "LOGIN", "0002"),
        (CLEANER, "BYPASSRLS", "0004"),
        (CLEANER, "LOGIN", "0004"),
    ],
)
def test_a_role_with_too_much_power_stops_the_migration(
    postgres_database: str, migrated_template: str, role: str, power: str, before: str
) -> None:
    TOOL.forward(postgres_database, before)
    with psycopg.connect(postgres_database, autocommit=True) as operator:
        operator.execute(f"ALTER ROLE {role} {power}")
        try:
            with pytest.raises(Exception, match="has too much power"):
                TOOL.forward(postgres_database)
        finally:
            operator.execute(f"ALTER ROLE {role} NO{power}")
    assert TOOL.stored_version(postgres_database) == before


def test_a_short_password_is_refused(
    postgres_database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = {
        TOOL.URL_SETTING: postgres_database,
        "PENNYTRACK_NEW_APP_PASSWORD": "too-short-secret",
        "PENNYTRACK_NEW_BACKUP_PASSWORD": "x" * 40,
    }
    assert TOOL.main(["logins"], given) == 1
    printed = capsys.readouterr()
    assert "at least 24 characters" in printed.err
    assert "too-short-secret" not in printed.out + printed.err


def test_going_back_never_counts_too_few_rows(
    hosted_database: str, accounts: list[uuid.UUID]
) -> None:
    # A login that is bound by the rules would count 0, which looks harmless.
    with pytest.raises(REFUSED):
        TOOL.losses(hosted_database, "0001")
    counted = TOOL.losses(as_operator(hosted_database), "0001")
    assert counted[0] == "  - expenses: 50 rows"
