"""Invitations and Google identities in a real Postgres (migration 0003)."""

import importlib.util
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import psycopg
import pytest
from fake_google import FakeGoogle
from postgres import as_operator
from test_sign_in import create, new_browser, settings_for, sign_in

from pennytrack.repository import StorageError
from pennytrack_hosted.accounts import PostgresAccounts
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase, use_account
from pennytrack_hosted.sessions import PostgresSessions

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "invitations.py"
REFUSED = psycopg.errors.InsufficientPrivilege
SAM = "sam@example.com"


def load_command() -> Callable[..., int]:
    """Return main() of scripts/invitations.py, which is not a package."""
    spec = importlib.util.spec_from_file_location("invitations", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


def nobody() -> uuid.UUID:
    raise AssertionError("Signing in must not need an account.")


@pytest.fixture
def database(hosted_database: str) -> Iterator[RequestDatabase]:
    found = RequestDatabase(hosted_database, PostgresStorage, nobody)
    yield found
    found.close()


@pytest.fixture
def accounts(database: RequestDatabase) -> PostgresAccounts:
    return PostgresAccounts(database)


@pytest.fixture
def operator(hosted_database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(as_operator(hosted_database), autocommit=True) as connection:
        yield connection


@pytest.fixture
def app(hosted_database: str) -> Iterator[psycopg.Connection]:
    """A connection with the website's restricted login."""
    with psycopg.connect(hosted_database, autocommit=True) as connection:
        yield connection


def invite(operator: psycopg.Connection, email: str, days: int = 14) -> None:
    operator.execute(
        "INSERT INTO pennytrack.invitations (email, created_at, expires_at) VALUES "
        "(%s, now() - interval '30 days', now() + make_interval(days => %s))",
        [email, days],
    )


def count(operator: psycopg.Connection, table: str) -> int:
    row = operator.execute(f"SELECT count(*) FROM pennytrack.{table}").fetchone()
    assert row is not None
    return row[0]


# Making an account


def test_an_invitation_makes_one_account_and_is_gone(
    accounts: PostgresAccounts, operator: psycopg.Connection
) -> None:
    invite(operator, "Sam@Example.com")
    assert accounts.sign_in("1", SAM) is None
    assert accounts.is_invited("SAM@example.COM")
    account = accounts.create("1", SAM)
    assert account is not None
    assert count(operator, "invitations") == 0
    assert not accounts.is_invited(SAM)
    # The invitation is used up, so another person cannot use it as well.
    assert accounts.create("2", SAM) is None
    # The same person gets the same account.
    assert accounts.create("1", SAM) == accounts.sign_in("1", SAM) == account
    assert count(operator, "accounts") == 1


def test_without_an_invitation_nothing_is_kept(
    accounts: PostgresAccounts, operator: psycopg.Connection
) -> None:
    invite(operator, "other@example.com")
    invite(operator, "late@example.com", days=-1)
    for email in (
        SAM,
        "late@example.com",
        "",
        "other@example.co",
        "%",
        "_@example.com",
    ):
        assert not accounts.is_invited(email)
        assert accounts.create("1", email) is None
    assert count(operator, "accounts") == count(operator, "google_identities") == 0
    assert count(operator, "invitations") == 2


@pytest.mark.parametrize(
    ("invited", "other"),
    [
        # Rules for all languages would call each of these pairs the same.
        ("strasse@example.com", "stra\u00dfe@example.com"),
        ("kim@example.com", "\u212aim@example.com"),
        ("sam@example.com", "\u017fam@example.com"),
        ("sam@example.com", "s\u0430m@example.com"),
        ("sam@example.com", " sam@example.com"),
        ("sam@example.com", "sam+1@example.com"),
    ],
)
def test_an_address_that_only_looks_the_same_is_not_invited(
    accounts: PostgresAccounts, operator: psycopg.Connection, invited: str, other: str
) -> None:
    invite(operator, invited)
    assert not accounts.is_invited(other)
    assert accounts.create("1", other) is None
    assert accounts.is_invited(invited.upper())


def test_the_newest_address_is_kept_but_never_used_to_find_anyone(
    accounts: PostgresAccounts, operator: psycopg.Connection
) -> None:
    invite(operator, SAM)
    account = accounts.create("1", SAM)
    assert accounts.sign_in("1", "new@example.com") == account
    row = operator.execute("SELECT email FROM pennytrack.google_identities").fetchone()
    assert row == ("new@example.com",)
    assert accounts.sign_in("2", "new@example.com") is None


@pytest.mark.parametrize("same_person", [True, False])
def test_a_double_click_makes_one_account(
    accounts: PostgresAccounts, operator: psycopg.Connection, same_person: bool
) -> None:
    for turn in range(10):
        email = f"sam-{turn}@example.com"
        invite(operator, email)
        start = Barrier(4)

        def press(place: int) -> uuid.UUID | None:
            person = f"{turn}-{0 if same_person else place}"  # noqa: B023
            start.wait()  # noqa: B023
            return accounts.create(person, email)  # noqa: B023

        with ThreadPoolExecutor(4) as people:
            made = list(people.map(press, range(4)))
        if same_person:
            assert len(set(made)) == 1 and None not in made
        else:
            assert sum(account is not None for account in made) == 1
        assert count(operator, "accounts") == turn + 1


def test_two_invitations_for_one_person_make_one_account(
    accounts: PostgresAccounts, operator: psycopg.Connection
) -> None:
    for turn in range(10):
        emails = [f"{name}-{turn}@example.com" for name in ("home", "work")]
        for email in emails:
            invite(operator, email)
        with ThreadPoolExecutor(2) as people:
            made = list(
                people.map(lambda email: accounts.create(f"{turn}", email), emails)  # noqa: B023
            )
        assert made[0] == made[1] is not None
        assert count(operator, "accounts") == turn + 1


# What the website may not do


def test_the_website_has_no_right_to_the_invitations(
    app: psycopg.Connection, operator: psycopg.Connection
) -> None:
    invite(operator, SAM)
    for query in (
        "SELECT count(*) FROM pennytrack.invitations",
        "INSERT INTO pennytrack.invitations (email, expires_at) "
        "VALUES ('x@example.com', now() + interval '1 day')",
        "UPDATE pennytrack.invitations SET expires_at = now() + interval '9 days'",
        "DELETE FROM pennytrack.invitations",
        "TRUNCATE pennytrack.invitations",
    ):
        with pytest.raises(REFUSED):
            app.execute(query)
    assert count(operator, "invitations") == 1


def test_the_website_sees_only_its_own_account_s_address(
    app: psycopg.Connection, accounts: PostgresAccounts, operator: psycopg.Connection
) -> None:
    made = {}
    for person in ("1", "2"):
        invite(operator, f"{person}@example.com")
        made[person] = accounts.create(person, f"{person}@example.com")
    look = "SELECT email FROM pennytrack.google_identities"
    assert app.execute(look).fetchall() == []
    with app.transaction():
        use_account(app, made["1"])
        assert app.execute(look).fetchall() == [("1@example.com",)]
    for query in (
        "INSERT INTO pennytrack.google_identities VALUES (%s, '3', 'x@example.com')",
        "UPDATE pennytrack.google_identities SET account_id = %s",
        "UPDATE pennytrack.google_identities SET google_id = '9' WHERE account_id = %s",
        "DELETE FROM pennytrack.google_identities WHERE account_id = %s",
    ):
        with pytest.raises(REFUSED), app.transaction():
            use_account(app, made["1"])
            app.execute(query, [made["1"]])


def test_the_functions_are_locked_down(operator: psycopg.Connection) -> None:
    rows = operator.execute(
        "SELECT proname, proowner::regrole::text, prosecdef, proconfig, "
        "has_function_privilege('pennytrack_app', oid, 'EXECUTE'), "
        "has_function_privilege('pennytrack_backup', oid, 'EXECUTE') "
        "FROM pg_proc WHERE pronamespace = 'pennytrack'::regnamespace"
    ).fetchall()
    signing_in = {"sign_in", "is_invited", "create_account"}
    signing_in |= {"start_session", "use_session", "end_session", "own_sessions"}
    signing_in |= {"replace_session", "delete_own_account"}
    owners = dict.fromkeys(signing_in, "pennytrack_signin")
    owners["forget_old_previews"] = "pennytrack_cleaner"
    owners["forget_old_uses"] = "pennytrack_cleaner"
    owners["forget_old_events"] = "pennytrack_cleaner"
    assert {row[0]: row[1] for row in rows} == owners
    for name, _, *rest in rows:
        fixed = ["search_path=pg_catalog, pg_temp"]
        assert rest == [True, fixed, True, False], name


def test_the_role_for_signing_in_can_do_nothing_else(
    operator: psycopg.Connection,
) -> None:
    role = operator.execute(
        "SELECT rolcanlogin, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
        "FROM pg_roles WHERE rolname = 'pennytrack_signin'"
    ).fetchone()
    assert role == (False,) * 5
    rights = operator.execute(
        "SELECT has_schema_privilege('pennytrack_signin', 'pennytrack', 'CREATE'), "
        "has_table_privilege('pennytrack_signin', 'pennytrack.accounts', 'SELECT')"
    ).fetchone()
    assert rights == (False, False)
    private = ("expenses", "categories", "budget_changes", "settings")
    for table in (*private, "import_previews"):
        row = operator.execute(
            "SELECT has_table_privilege('pennytrack_signin', %s, "
            "'SELECT, INSERT, UPDATE, DELETE')",
            [f"pennytrack.{table}"],
        ).fetchone()
        assert row == (False,), table


def test_a_planted_function_or_table_is_not_used(
    app: psycopg.Connection, operator: psycopg.Connection
) -> None:
    invite(operator, "other@example.com")
    app.execute(
        "CREATE TEMPORARY TABLE invitations AS SELECT 'sam@example.com' AS email_key, "
        "now() + interval '1 day' AS expires_at"
    )
    app.execute(
        "CREATE FUNCTION pg_temp.lower(text) RETURNS text LANGUAGE sql "
        "AS $$ SELECT 'other@example.com' $$"
    )
    app.execute("SET search_path = pg_temp, pg_catalog")
    ask = "SELECT pennytrack.is_invited('sam@example.com')"
    assert app.execute(ask).fetchone() == (False,)


@pytest.mark.parametrize(
    "email",
    ["no-at", "two@at@example.com", "sp ace@example.com", "s\u00e4m@example.com"],
)
def test_the_database_refuses_an_invitation_that_cannot_be_right(
    operator: psycopg.Connection, email: str
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        invite(operator, email)


# The website with its database


def test_from_the_invitation_to_the_account(
    hosted_database: str,
    database: RequestDatabase,
    accounts: PostgresAccounts,
    operator: psycopg.Connection,
    google: FakeGoogle,
) -> None:
    site = create_hosted_app(
        settings_for(hosted_database),
        accounts=accounts,
        session_store=PostgresSessions(database),
    )
    database.register(site)
    browser = new_browser(site)
    assert sign_in(browser, google).status_code == 403
    invite(operator, SAM)
    assert sign_in(browser, google).headers["Location"] == "/sign-in/new-account"
    assert count(operator, "accounts") == 0
    assert create(browser).headers["Location"] == "/"
    assert count(operator, "accounts") == 1
    rows = operator.execute(
        "SELECT i.email, s.key, s.value FROM pennytrack.settings s "
        "JOIN pennytrack.google_identities i USING (account_id)"
    ).fetchall()
    assert rows == [(SAM, "time_zone", "Australia/Melbourne")]
    # Another day, in another browser.
    assert sign_in(new_browser(site), google).headers["Location"] == "/"


def test_a_change_that_fails_is_undone_and_leaves_a_clean_connection(
    database: RequestDatabase, operator: psycopg.Connection
) -> None:
    invite(operator, SAM)
    for _ in range(6):
        with pytest.raises(StorageError), database.without_account() as connection:
            connection.execute("SELECT pennytrack.create_account('1', %s)", [SAM])
            connection.execute("SELECT 1 / 0")
    assert count(operator, "accounts") == 0
    assert count(operator, "invitations") == 1
    with database.without_account() as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)


# The operator's command


@pytest.fixture
def command(
    hosted_database: str, monkeypatch: pytest.MonkeyPatch
) -> Callable[[str, str], int]:
    main = load_command()

    def run(what: str, typed: str = "") -> int:
        monkeypatch.setattr("builtins.input", lambda question: typed)
        address = {"PENNYTRACK_MIGRATION_DATABASE_URL": as_operator(hosted_database)}
        return main([what], address)

    return run


def test_the_operator_invites_lists_and_takes_back(
    command: Callable[..., int],
    accounts: PostgresAccounts,
    operator: psycopg.Connection,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert command("add", " Sam@Example.com ") == 0
    left = operator.execute(
        "SELECT round(extract(epoch FROM expires_at - now()) / 86400) "
        "FROM pennytrack.invitations"
    ).fetchone()
    assert left == (14,)
    assert accounts.is_invited(SAM)
    invite(operator, "late@example.com", days=-1)
    capsys.readouterr()
    assert command("list") == 0
    printed = capsys.readouterr().out
    assert "Sam@Example.com: invited until" in printed
    assert "late@example.com: invitation EXPIRED" in printed
    assert "0 with an account, 2 invited" in printed
    assert command("remove", "SAM@example.com") == 0
    assert not accounts.is_invited(SAM)
    assert command("remove", SAM) == 1


def test_inviting_again_gives_new_days(
    command: Callable[..., int],
    accounts: PostgresAccounts,
    operator: psycopg.Connection,
) -> None:
    invite(operator, SAM, days=-1)
    assert not accounts.is_invited(SAM)
    assert command("add", "SAM@example.com") == 0
    assert accounts.is_invited(SAM)
    assert count(operator, "invitations") == 1


def test_a_member_needs_no_invitation(
    command: Callable[..., int],
    accounts: PostgresAccounts,
    operator: psycopg.Connection,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invite(operator, SAM)
    accounts.create("1", SAM)
    assert command("add", "SAM@example.com") == 1
    assert "has an account already" in capsys.readouterr().err
    assert count(operator, "invitations") == 0


@pytest.mark.parametrize(
    "typed", ["", "sam", "sam@example", "s\u00e4m@example.com", "a b@example.com"]
)
def test_an_address_that_cannot_be_right_is_refused(
    command: Callable[..., int], operator: psycopg.Connection, typed: str
) -> None:
    assert command("add", typed) == 1
    assert count(operator, "invitations") == 0


def test_no_answer_to_the_question_is_a_clear_stop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def closed(question: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    address = {"PENNYTRACK_MIGRATION_DATABASE_URL": "postgresql://127.0.0.1:1/none"}
    assert load_command()(["add"], address) == 1
    assert "No address was given" in capsys.readouterr().err


def test_the_command_never_shows_the_database_s_address(
    capfd: pytest.CaptureFixture[str],
) -> None:
    url = "postgresql://operator:made-up-password@127.0.0.1:1/somewhere"
    assert load_command()(["list"], {"PENNYTRACK_MIGRATION_DATABASE_URL": url}) == 1
    printed = capfd.readouterr()
    for private in ("made-up-password", "operator", "127.0.0.1"):
        assert private not in printed.out + printed.err


def test_the_website_s_login_cannot_invite(
    hosted_database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = {
        "PENNYTRACK_MIGRATION_DATABASE_URL": hosted_database,
        "PENNYTRACK_INVITE_EMAIL": SAM,
    }
    assert load_command()(["add"], given) == 1
    assert "InsufficientPrivilege" in capsys.readouterr().err
