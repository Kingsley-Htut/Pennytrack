"""Deleting an account for good, also after a restore (FR-56, ADR 0048)."""

import logging
import re
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping
from urllib.parse import urlsplit

import psycopg
import pytest
from conftest import APP_PASSWORD, BACKUP_PASSWORD, LIST_PASSWORD, load_list_tool
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from made_up_google import LIST_URL
from postgres import as_operator, signed_in_as, temporary_database
from psycopg import conninfo, sql
from test_import_everything import words
from test_isolation import TABLES, key_of
from test_limits import account_of
from test_member_pages_database import operator, people, send, token
from test_migrations_postgres import TOOL as MIGRATIONS
from test_sign_in import BASE, create, get, new_browser, settings_for, sign_in

from pennytrack.repository import StorageError
from pennytrack_hosted import account_deletion
from pennytrack_hosted.__main__ import build_website
from pennytrack_hosted.account_deletion import DeletedAccounts, ListError
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account
from pennytrack_hosted.sessions import COOKIE

__all__ = ["operator", "people"]

TOOL = load_list_tool()
PAGE = "/settings/delete-account"
SAM = "sam@example.com"
REFUSED = psycopg.errors.InsufficientPrivilege
# Everything that has a row for each account, and does not outlive it.
OWN = (*(set(TABLES) - {"security_events"}), "sessions")


@pytest.fixture
def site(hosted_database: str, deleted_list: str) -> Iterator[Flask]:
    """The whole website with a list that works. ``people`` uses it."""
    app, database = build_website(settings_for(hosted_database, deleted_list))
    yield app
    database.close()


@pytest.fixture
def listed(deleted_list: str) -> Iterator[Callable[[], list[uuid.UUID]]]:
    """Return the accounts on the list, as the operator sees it."""
    with psycopg.connect(as_operator(deleted_list), autocommit=True) as connection:

        def read() -> list[uuid.UUID]:
            query = "SELECT account_id FROM pennytrack.deleted_accounts ORDER BY 1"
            return [account for (account,) in connection.execute(query)]

        yield read


def delete(browser: FlaskClient, email: str = SAM):  # type: ignore[no-untyped-def]
    return send(browser, PAGE, email=email)


def rows_of(operator: psycopg.Connection, account: uuid.UUID) -> dict[str, list[str]]:
    """Return what is stored about an account, without what signing in changes."""
    found = {}
    for table in OWN:
        query = sql.SQL("SELECT t::text FROM {} t WHERE {} = %s ORDER BY 1").format(
            sql.Identifier("pennytrack", table),
            sql.Identifier("account_id" if table == "sessions" else key_of(table)),
        )
        found[table] = [text for (text,) in operator.execute(query, [account])]
    return found


def copy_of(site: Flask, browser: FlaskClient) -> FlaskClient:
    """Return another browser with the same cookies."""
    copy = new_browser(site)
    for cookie in browser._cookies.values():
        copy.set_cookie(cookie.key, cookie.value, domain=cookie.domain, secure=True)
    return copy


def fill(browser: FlaskClient) -> None:
    """Give an account something in every table."""
    send(browser, "/categories", name="Hobby")
    send(browser, "/budgets/set", budget="overall", month="2026-12", amount="9.00")
    get(browser, "/api/export")


# What a member sees


def test_the_account_and_everything_in_it_is_gone(
    site: Flask,
    google: FakeGoogle,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    listed: Callable[[], list[uuid.UUID]],
) -> None:
    sam, kim = account_of(operator, "sam"), account_of(operator, "kim")
    for browser in people.values():
        fill(browser)
    google.google_id, google.email = "0", SAM
    elsewhere = new_browser(site)
    sign_in(elsewhere, google)
    kims = rows_of(operator, kim)
    before = rows_of(operator, sam)
    assert {table for table, rows in before.items() if not rows} == {"import_previews"}
    reply = delete(people["sam"])
    assert (reply.status_code, reply.headers["Location"]) == (303, "/account-deleted")
    assert not any(rows_of(operator, sam).values())
    assert rows_of(operator, kim) == kims
    assert listed() == [sam]
    page = get(people["sam"], "/account-deleted")
    assert "Your account is deleted" in words(page)
    assert people["sam"].get_cookie(COOKIE, domain="pennytrack.example") is None
    # Every other browser is out at once, and is not told that the data is still there.
    reply = get(elsewhere, "/expenses")
    assert reply.status_code == 401
    assert "unless you deleted your account" in words(reply)
    # The Google account is a stranger's now.
    again = new_browser(site)
    assert sign_in(again, google).status_code == 403
    kinds = operator.execute(
        "SELECT kind FROM pennytrack.security_events WHERE account_id = %s ORDER BY id",
        [sam],
    ).fetchall()
    assert kinds[-1] == ("account_deleted",)
    assert get(people["kim"], "/expenses").status_code == 200


def test_the_question_says_what_will_be_deleted(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam = people["sam"]
    page = words(get(sam, PAGE))
    assert "This deletes 1 expense, with your settings and your sign-in." in page
    fill(sam)
    send(sam, "/categories", name="Garden")
    page = words(get(sam, PAGE))
    assert "1 expense, 1 budget change and 2 categories of your own" in page
    assert "up to 30 days" in page and "about 90 days" in page
    operator.execute(
        "DELETE FROM pennytrack.categories WHERE name_key = 'garden'",
    )
    assert "1 category of your own" in words(get(sam, PAGE))
    for table in ("expenses", "budget_changes", "categories"):
        operator.execute(f"DELETE FROM pennytrack.{table}".encode())
    assert "Nothing else is recorded." in words(get(sam, PAGE))
    assert f'href="{PAGE}"' in get(sam, "/settings").text


@pytest.mark.parametrize("typed", ["", "sam", "kim@example.com", "sam@example.co"])
def test_only_the_right_address_deletes(
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    listed: Callable[[], list[uuid.UUID]],
    typed: str,
) -> None:
    before = rows_of(operator, account_of(operator, "sam"))
    reply = delete(people["sam"], typed)
    assert reply.status_code == 400
    assert "exactly as it is shown" in words(reply)
    assert 'aria-invalid="true"' in reply.text
    assert 'href="#email"' in reply.text
    assert rows_of(operator, account_of(operator, "sam")) == before
    assert listed() == []


def test_capitals_and_spaces_do_not_matter(people: dict[str, FlaskClient]) -> None:
    assert delete(people["sam"], " Sam@Example.com ").status_code == 303


def test_it_needs_the_form_s_own_code(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    reply = people["sam"].post(PAGE, data={"email": SAM}, base_url=BASE)
    assert reply.status_code == 400
    assert account_of(operator, "sam")


def test_the_farewell_is_shown_once_and_to_nobody_else(
    site: Flask, people: dict[str, FlaskClient]
) -> None:
    for browser in (new_browser(site), people["kim"]):
        reply = get(browser, "/account-deleted")
        assert (reply.status_code, reply.headers["Location"]) == (303, "/")
    delete(people["sam"])
    assert get(people["sam"], "/account-deleted").status_code == 200
    assert get(people["sam"], "/account-deleted").status_code == 303


def test_a_new_invitation_starts_an_empty_account(
    site: Flask,
    google: FakeGoogle,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
) -> None:
    old = account_of(operator, "sam")
    delete(people["sam"])
    invite = (
        "INSERT INTO pennytrack.invitations (email, expires_at) "
        "VALUES (%s, now() + interval '1 day')"
    )
    operator.execute(invite, [SAM])
    google.google_id, google.email = "0", SAM
    browser = new_browser(site)
    sign_in(browser, google)
    assert create(browser).status_code == 303
    assert account_of(operator, "sam") != old
    assert get(browser, "/api/expenses").get_json()["expenses"] == []
    # An invitation that was never used holds the address as well.
    operator.execute(invite, ["SAM@example.com"])
    operator.execute(invite, ["kim@example.com"])
    delete(browser)
    left = operator.execute("SELECT email FROM pennytrack.invitations").fetchall()
    assert left == [("kim@example.com",)]


# When a step fails


def test_without_the_list_nothing_is_deleted(
    hosted_database: str,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    account = account_of(operator, "sam")
    before = rows_of(operator, account)
    real = psycopg.connect

    def connect(url: str, **options: object) -> psycopg.Connection:
        raise psycopg.OperationalError(f"no answer from {url}")

    monkeypatch.setattr(account_deletion.psycopg, "connect", connect)
    with caplog.at_level(logging.WARNING):
        reply = delete(people["sam"])
    monkeypatch.setattr(account_deletion.psycopg, "connect", real)
    assert reply.status_code == 503
    assert "Your account was not deleted" in words(reply)
    assert f'href="{PAGE}"' in reply.text
    assert rows_of(operator, account) == before
    assert "the list said no (OperationalError)" in caplog.text
    for private in (SAM, str(account), LIST_PASSWORD, "no answer"):
        assert private not in caplog.text
    # Trying again works.
    assert delete(people["sam"]).status_code == 303


def test_what_the_main_database_refuses_is_not_listed(
    people: dict[str, FlaskClient],
    listed: Callable[[], list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(storage: PostgresStorage) -> bool:
        raise StorageError("made-up")

    monkeypatch.setattr(PostgresStorage, "delete_account", refuse)
    reply = delete(people["sam"])
    assert reply.status_code == 503
    assert "Your account was not deleted" in words(reply)
    assert listed() == []


def test_nothing_is_saved_before_the_list_has_it(
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    listed: Callable[[], list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sam = account_of(operator, "sam")
    real = DeletedAccounts.add
    seen = []

    def add(deleted: DeletedAccounts, account: uuid.UUID) -> None:
        seen.append((account_of(operator, "sam"), listed()))
        real(deleted, account)
        seen.append((account_of(operator, "sam"), listed()))

    monkeypatch.setattr(DeletedAccounts, "add", add)
    assert delete(people["sam"]).status_code == 303
    assert seen == [(sam, []), (sam, [sam])]


def test_a_last_step_without_an_answer_is_not_called_a_success(
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    listed: Callable[[], list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The connection breaks after the list was told, before the change is saved."""
    sam = account_of(operator, "sam")
    real = DeletedAccounts.add

    def add(deleted: DeletedAccounts, account: uuid.UUID) -> None:
        real(deleted, account)
        operator.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE usename = 'pennytrack_app' AND state = 'idle in transaction' "
            "AND datname = current_database()"
        )

    monkeypatch.setattr(DeletedAccounts, "add", add)
    reply = delete(people["sam"])
    monkeypatch.setattr(DeletedAccounts, "add", real)
    assert reply.status_code == 503
    assert "PennyTrack is not sure" in words(reply)
    assert listed() == [sam]
    # Still signed in, so it was not deleted. Trying again is no problem.
    assert get(people["sam"], PAGE).status_code == 200
    assert delete(people["sam"]).status_code == 303
    assert listed() == [sam]


# At the same moment


def at_once(
    operator: psycopg.Connection, database: str, *acts: Callable[[], object]
) -> list[object]:
    """Start these one after the other while the account is locked, then let go."""
    answers: list[object] = [None] * len(acts)

    def run(place: int) -> None:
        answers[place] = acts[place]()

    threads = [threading.Thread(target=run, args=[n]) for n in range(len(acts))]
    with psycopg.connect(as_operator(database)) as holder:
        holder.execute(
            "SELECT FROM pennytrack.accounts WHERE id = %s FOR UPDATE",
            [account_of(operator, "sam")],
        )
        for number, thread in enumerate(threads, 1):
            thread.start()
            wait_until_many_wait(operator, number)
    for thread in threads:
        thread.join(30)
    return answers


def wait_until_many_wait(operator: psycopg.Connection, number: int) -> None:
    for _ in range(200):
        row = operator.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database()"
        ).fetchone()
        if row == (number,):
            return
        threading.Event().wait(0.05)
    raise AssertionError("They did not wait for each other.")


def test_a_double_click_deletes_once_and_both_say_so(
    site: Flask,
    hosted_database: str,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    listed: Callable[[], list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sam = account_of(operator, "sam")
    real, noted = DeletedAccounts.add, []

    def add(deleted: DeletedAccounts, account: uuid.UUID) -> None:
        noted.append(account)
        real(deleted, account)

    monkeypatch.setattr(DeletedAccounts, "add", add)
    form = {"csrf_token": token(people["sam"]), "email": SAM}

    def click() -> object:
        browser = copy_of(site, people["sam"])
        return browser.post(PAGE, data=form, base_url=BASE).headers.get("Location")

    answers = at_once(operator, hosted_database, click, click)
    assert answers == ["/account-deleted"] * 2
    assert listed() == [sam]
    assert noted == [sam]
    row = operator.execute(
        "SELECT count(*) FROM pennytrack.security_events WHERE kind = 'account_deleted'"
    ).fetchone()
    assert row == (1,)


def test_an_expense_that_comes_too_late_leaves_nothing(
    site: Flask,
    hosted_database: str,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
) -> None:
    sam = account_of(operator, "sam")
    code = token(people["sam"])

    def click() -> object:
        form = {"csrf_token": code, "email": SAM}
        return copy_of(site, people["sam"]).post(PAGE, data=form, base_url=BASE)

    def add() -> object:
        form = {"csrf_token": code, "date": "2026-12-10", "amount": "1.00"}
        form |= {"category": "Food", "description": "Too late"}
        browser = copy_of(site, people["sam"])
        return browser.post("/expenses/new", data=form, base_url=BASE)

    deleted, added = at_once(operator, hosted_database, click, add)
    assert deleted.status_code == 303  # type: ignore[attr-defined]
    assert added.status_code == 503  # type: ignore[attr-defined]
    assert not any(rows_of(operator, sam).values())


def test_the_browser_keeps_nothing_from_before(people: dict[str, FlaskClient]) -> None:
    delete(people["sam"])
    with people["sam"].session_transaction(base_url=BASE) as kept:
        assert set(kept) == {"farewell"}


def test_old_events_of_everybody_go_with_a_deletion(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    kim = account_of(operator, "kim")
    operator.execute(
        "UPDATE pennytrack.security_events SET happened_at = now() - interval '90 days'"
    )
    # Opening the page is no event, so only the deletion can clear them away.
    delete(people["sam"])
    rows = operator.execute("SELECT kind, account_id FROM pennytrack.security_events")
    assert [row[0] for row in rows if row[1] != kim] == ["account_deleted"]
    row = operator.execute("SELECT count(*) FROM pennytrack.security_events").fetchone()
    assert row == (1,)


# What the logins may do


def test_going_back_takes_the_right_to_delete_away(postgres_database: str) -> None:
    ask = "SELECT has_table_privilege('pennytrack_signin', 'pennytrack.accounts', %s)"
    for version, may in (("0011", True), ("0010", False)):
        if may:
            MIGRATIONS.forward(postgres_database, version)
        else:
            MIGRATIONS.back(postgres_database)
        assert MIGRATIONS.stored_version(postgres_database) == version
        with psycopg.connect(postgres_database) as connection:
            assert connection.execute(ask, ["DELETE"]).fetchone() == (may,)


def test_the_list_is_reached_encrypted(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def connect(url: str, **options: object) -> psycopg.Connection:
        asked.append(conninfo.conninfo_to_dict(url))
        raise psycopg.OperationalError

    monkeypatch.setattr(account_deletion.psycopg, "connect", connect)
    with pytest.raises(ListError):
        DeletedAccounts(LIST_URL).add(uuid.uuid4())
    assert asked[0]["sslmode"] == "require"


def test_the_function_deletes_only_the_account_of_its_transaction(
    hosted_database: str, people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam, kim = account_of(operator, "sam"), account_of(operator, "kim")
    ask = "SELECT pennytrack.delete_own_account()"
    with psycopg.connect(hosted_database, autocommit=True) as website:
        # Nobody's transaction deletes nothing.
        assert website.execute(ask).fetchone() == (False,)
        for account in (sam, kim):
            with pytest.raises(REFUSED), website.transaction():
                use_account(website, sam)
                website.execute(
                    "DELETE FROM pennytrack.accounts WHERE id = %s", [account]
                )
        with website.transaction():
            use_account(website, sam)
            assert website.execute(ask).fetchone() == (True,)
            assert website.execute(ask).fetchone() == (False,)
    assert not any(rows_of(operator, sam).values())
    assert all(rows_of(operator, kim)[table] for table in ("accounts", "expenses"))


def test_a_rule_keeps_the_function_s_role_to_one_account(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    """Even if the function forgot to say which one."""
    sam, kim = account_of(operator, "sam"), account_of(operator, "kim")
    with operator.transaction():
        use_account(operator, sam)
        operator.execute("SET LOCAL ROLE pennytrack_signin")
        operator.execute("DELETE FROM pennytrack.accounts")
    left = operator.execute("SELECT id FROM pennytrack.accounts").fetchall()
    assert left == [(kim,)]


def test_the_website_can_only_add_to_the_list(
    deleted_list: str, listed: Callable[[], list[uuid.UUID]]
) -> None:
    account = uuid.uuid4()
    with psycopg.connect(deleted_list, autocommit=True) as website:
        for query in (
            "SELECT * FROM pennytrack.deleted_accounts",
            "INSERT INTO pennytrack.deleted_accounts VALUES (gen_random_uuid())",
            "UPDATE pennytrack.deleted_accounts SET deleted_at = now()",
            "DELETE FROM pennytrack.deleted_accounts",
            "TRUNCATE pennytrack.deleted_accounts",
            "CREATE TABLE pennytrack.mine (x int)",
        ):
            with pytest.raises(REFUSED):
                website.execute(query.encode())
    for _ in range(2):
        DeletedAccounts(deleted_list).add(account)
    assert listed() == [account]
    with psycopg.connect(as_operator(deleted_list)) as connection:
        others = connection.execute(
            "SELECT has_function_privilege('pg_monitor', "
            "'pennytrack.remember_deleted_account(uuid)', 'EXECUTE')"
        ).fetchone()
    assert others == (False,)


def test_a_login_that_can_read_the_list_is_refused(
    deleted_list: str, listed: Callable[[], list[uuid.UUID]]
) -> None:
    administrator = as_operator(deleted_list)
    with pytest.raises(ListError, match="too much power"):
        DeletedAccounts(administrator).add(uuid.uuid4())
    with psycopg.connect(administrator) as connection:
        connection.execute(
            "GRANT SELECT ON pennytrack.deleted_accounts TO pennytrack_recorder"
        )
    with pytest.raises(ListError, match="too much power"):
        DeletedAccounts(deleted_list).add(uuid.uuid4())
    assert listed() == []


def test_a_login_with_other_powers_is_refused(
    deleted_list: str, listed: Callable[[], list[uuid.UUID]]
) -> None:
    """It sees no table, but could make itself a login that does."""
    with psycopg.connect(as_operator(deleted_list), autocommit=True) as connection:
        connection.execute("ALTER ROLE pennytrack_recorder CREATEROLE")
        try:
            with pytest.raises(ListError, match="too much power"):
                DeletedAccounts(deleted_list).add(uuid.uuid4())
        finally:
            connection.execute("ALTER ROLE pennytrack_recorder NOCREATEROLE")
    assert listed() == []


def age(deleted_list: str, time: str, account: uuid.UUID | None = None) -> None:
    with psycopg.connect(as_operator(deleted_list)) as connection:
        connection.execute(
            "UPDATE pennytrack.deleted_accounts SET deleted_at = "
            "deleted_at - %s::interval WHERE %s::uuid IS NULL OR account_id = %s",
            [time, account, account],
        )


def test_the_list_forgets_after_90_days(
    deleted_list: str,
    listed: Callable[[], list[uuid.UUID]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    old, new, newer = sorted(uuid.uuid4() for _ in range(3))
    deleted = DeletedAccounts(deleted_list)
    deleted.add(old)
    age(deleted_list, "89 days")
    deleted.add(new)
    assert listed() == [old, new]
    # Noting it again starts its time again.
    deleted.add(old)
    age(deleted_list, "1 day")
    deleted.add(newer)
    assert listed() == [old, new, newer]
    age(deleted_list, "90 days", old)
    deleted.add(newer)
    assert listed() == [new, newer]
    age(deleted_list, "90 days", new)
    capsys.readouterr()
    assert TOOL.main(["show"], {TOOL.LIST_SETTING: as_operator(deleted_list)}) == 0
    printed = capsys.readouterr().out
    assert str(newer) in printed and str(new) not in printed
    assert "DONE: 1 on the list." in printed
    assert listed() == [newer]


# After a restore


@pytest.fixture
def restored(
    postgres_server: str,
    hosted_database: str,
    people: dict[str, FlaskClient],
    site: Flask,
    operator: psycopg.Connection,
) -> Iterator[str]:
    """A copy of the main database from before Sam deleted his account."""
    fill(people["sam"])
    name = urlsplit(hosted_database).path.removeprefix("/")
    # Postgres copies only a database that nobody uses.
    operator.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = current_database() AND pid <> pg_backend_pid()"
    )
    operator.close()
    with temporary_database(postgres_server, name) as address:
        assert delete(people["sam"]).status_code == 303
        yield address


def environment(restored: str, deleted_list: str) -> Mapping[str, str]:
    return {
        TOOL.LIST_SETTING: as_operator(deleted_list),
        TOOL.MAIN_SETTING: restored,
    }


def answer(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setattr("builtins.input", lambda question: text)


def test_a_deleted_account_is_deleted_again_after_a_restore(
    restored: str,
    deleted_list: str,
    listed: Callable[[], list[uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    given = environment(restored, deleted_list)
    with psycopg.connect(restored, autocommit=True) as connection:
        sam, kim = account_of(connection, "sam"), account_of(connection, "kim")
        before, kims = rows_of(connection, sam), rows_of(connection, kim)
        assert before["expenses"] and before["google_identities"]
        answer(monkeypatch, "yes")
        assert TOOL.main(["again"], given) == 1
        assert "Nothing was changed" in capsys.readouterr().err
        assert rows_of(connection, sam) == before
        answer(monkeypatch, "delete")
        assert TOOL.main(["again"], given) == 0
        printed = capsys.readouterr().out
        assert "1 on the list, 1 of them in the main database." in printed
        assert "DONE: 1 deleted again." in printed
        assert not any(rows_of(connection, sam).values())
        assert rows_of(connection, kim) == kims
        kinds = connection.execute(
            "SELECT kind FROM pennytrack.security_events "
            "WHERE account_id = %s ORDER BY id DESC LIMIT 1",
            [sam],
        ).fetchone()
        assert kinds == ("account_deleted",)
    # It stays on the list, for another restore. Nothing is asked now.
    monkeypatch.delattr("builtins.input")
    assert TOOL.main(["again"], given) == 0
    assert "nothing to delete again" in capsys.readouterr().out
    assert listed() == [sam]


@pytest.mark.parametrize("trace", ["security_events", "sessions"])
def test_an_account_that_was_used_afterwards_is_kept(
    restored: str,
    deleted_list: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trace: str,
) -> None:
    """Its deletion failed at the last step, and the member went on."""
    with psycopg.connect(restored, autocommit=True) as connection:
        sam = account_of(connection, "sam")
        column = {"security_events": "happened_at", "sessions": "last_used_at"}[trace]
        for time, kept in (("50 seconds", False), ("5 minutes", True)):
            connection.execute(
                sql.SQL(
                    "UPDATE {} SET {} = now() + %s::interval WHERE account_id = %s"
                ).format(sql.Identifier("pennytrack", trace), sql.Identifier(column)),
                [time, sam],
            )
            answer(monkeypatch, "no")
            code = TOOL.main(["again"], environment(restored, deleted_list))
            printed = capsys.readouterr().out
            assert (code == 0) == kept
            assert (f"KEPT  {sam}" in printed) == kept
        assert account_of(connection, "sam") == sam


def test_no_answer_deletes_nothing(
    restored: str, deleted_list: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def nobody(question: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", nobody)
    assert TOOL.main(["again"], environment(restored, deleted_list)) == 1
    with psycopg.connect(restored) as connection:
        assert account_of(connection, "sam")


def test_a_login_that_cannot_see_everything_is_no_reason_to_say_done(
    restored: str, deleted_list: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rules would hide the accounts from it, as if there were none."""
    given = {
        TOOL.LIST_SETTING: as_operator(deleted_list),
    }
    for login, password in (
        ("pennytrack_backup", BACKUP_PASSWORD),
        ("pennytrack_app", APP_PASSWORD),
    ):
        given[TOOL.MAIN_SETTING] = signed_in_as(restored, login, password)
        assert TOOL.main(["again"], given) == 1
        printed = capsys.readouterr()
        assert "DONE" not in printed.out
        assert "the database said no (InsufficientPrivilege)" in printed.err


# The operator's tool


def test_setting_up_again_keeps_the_list(
    deleted_list: str, listed: Callable[[], list[uuid.UUID]]
) -> None:
    account = uuid.uuid4()
    DeletedAccounts(deleted_list).add(account)
    given = {
        TOOL.LIST_SETTING: as_operator(deleted_list),
        TOOL.PASSWORD_SETTING: "another-made-up-password",
    }
    assert TOOL.main(["set-up"], given) == 0
    assert listed() == [account]
    with pytest.raises(ListError):
        DeletedAccounts(deleted_list).add(account)
    DeletedAccounts(
        signed_in_as(deleted_list, TOOL.LOGIN, "another-made-up-password")
    ).add(account)


def test_an_operator_with_limited_powers_can_set_it_up(postgres_server: str) -> None:
    """As at Neon, where nobody is all-powerful."""
    name, password = f"limited_{uuid.uuid4().hex[:8]}", "made-up-operator-password"
    with (
        temporary_database(postgres_server) as address,
        psycopg.connect(address, autocommit=True) as server,
    ):
        # The roles belong to the whole server, and another test may have made them.
        server.execute(f"CREATE ROLE {name} LOGIN CREATEROLE PASSWORD '{password}'")
        database = str(conninfo.conninfo_to_dict(address)["dbname"])
        server.execute(f'ALTER DATABASE "{database}" OWNER TO {name}')
        for role in (TOOL.LOGIN, TOOL.OWNER):
            server.execute(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = "
                f"'{role}') THEN CREATE ROLE {role}; END IF; END $$"
            )
            server.execute(f"GRANT {role} TO {name} WITH ADMIN TRUE")
        try:
            given = {
                TOOL.LIST_SETTING: signed_in_as(address, name, password),
                TOOL.PASSWORD_SETTING: LIST_PASSWORD,
            }
            for _ in range(2):
                assert TOOL.main(["set-up"], given) == 0
            account = uuid.uuid4()
            DeletedAccounts(signed_in_as(address, TOOL.LOGIN, LIST_PASSWORD)).add(
                account
            )
            assert TOOL.main(["show"], given) == 0
        finally:
            server.execute(f"DROP OWNED BY {name}, {TOOL.OWNER}, {TOOL.LOGIN}")
            server.execute(f'ALTER DATABASE "{database}" OWNER TO CURRENT_USER')
            server.execute(f"DROP ROLE {name}")


def test_the_main_database_is_not_taken_for_the_list(
    hosted_database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = {
        TOOL.LIST_SETTING: as_operator(hosted_database),
        TOOL.PASSWORD_SETTING: LIST_PASSWORD,
    }
    assert TOOL.main(["set-up"], given) == 1
    assert "That is the main database" in capsys.readouterr().err


def test_problems_name_no_address_or_password(
    deleted_list: str, capsys: pytest.CaptureFixture[str]
) -> None:
    address = as_operator(deleted_list)
    short = {TOOL.LIST_SETTING: address, TOOL.PASSWORD_SETTING: "short-words"}
    assert TOOL.main(["set-up"], short) == 1
    wrong = {TOOL.LIST_SETTING: signed_in_as(address, "nobody", "secret-words")}
    assert TOOL.main(["show"], wrong) == 1
    printed = "".join(capsys.readouterr())
    assert "at least 24 characters" in printed
    assert "the database said no (OperationalError)" in printed
    for private in ("short-words", "secret-words", "127.0.0.1"):
        assert private not in printed


def test_nothing_on_the_page_names_the_account_id(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    assert str(account_of(operator, "sam")) not in get(people["sam"], PAGE).text
    assert re.search(r'<input[^>]*name="email" value=""', get(people["sam"], PAGE).text)
