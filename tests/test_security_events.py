"""Security events: what is recorded, for whom, and for how long (NFR-36)."""

import json
import re
import uuid
from collections.abc import Callable

import psycopg
import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from test_import_everything import content_of, empty, preview, words
from test_limits import account_of, fill
from test_member_pages_database import operator, people, send, site
from test_migrations_postgres import TOOL
from test_postgres_drafts import code_in
from test_sign_in import create, get, new_browser, sign_in
from test_sign_in_database import command, invite

from pennytrack_hosted.activity import SHOWN, WORDS
from pennytrack_hosted.limits import EXPORT
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

__all__ = ["command", "operator", "people", "site"]


def events(operator: psycopg.Connection, name: str = "sam") -> list[str]:
    """Return the kinds of an account's events, oldest first."""
    rows = operator.execute(
        "SELECT kind FROM pennytrack.security_events WHERE account_id = %s ORDER BY id",
        [account_of(operator, name)],
    )
    return [kind for (kind,) in rows]


def forget(operator: psycopg.Connection) -> None:
    operator.execute("DELETE FROM pennytrack.security_events")


def again(site: Flask, google: FakeGoogle, name: str = "sam") -> FlaskClient:
    """Sign somebody in with another browser."""
    google.google_id = {"sam": "0", "kim": "1"}[name]
    google.email = f"{name}@example.com"
    browser = new_browser(site)
    sign_in(browser, google)
    return browser


# What is recorded


def test_from_the_account_to_signing_out(
    site: Flask,
    google: FakeGoogle,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
) -> None:
    assert events(operator) == ["account_created", "signed_in"]
    forget(operator)
    browser = again(site, google)
    get(browser, "/")
    send(browser, "/sign-out")
    assert events(operator) == ["signed_in", "signed_out"]
    # Nobody is signed in there any more, so this is no event.
    get(browser, "/")
    assert events(operator) == ["signed_in", "signed_out"]
    assert events(operator, "kim") == []


def test_signing_in_again_in_the_same_browser_is_no_sign_out(
    google: FakeGoogle, people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    forget(operator)
    google.google_id, google.email = "0", "sam@example.com"
    sign_in(people["sam"], google)
    assert events(operator) == ["signed_in"]
    row = operator.execute(
        "SELECT count(*) FROM pennytrack.sessions WHERE account_id = %s",
        [account_of(operator, "sam")],
    ).fetchone()
    assert row == (1,)


def test_blocking_is_recorded_and_so_is_a_try_to_come_back(
    site: Flask,
    google: FakeGoogle,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    command: Callable[..., int],
) -> None:
    forget(operator)
    assert command("block", "sam@example.com") == 0
    assert command("block", "sam@example.com") == 1
    google.google_id, google.email = "0", "sam@example.com"
    reply = sign_in(new_browser(site), google)
    assert "Your access has been stopped" in words(reply)
    assert events(operator) == ["blocked", "refused_blocked"]
    forget(operator)
    assert command("unblock", "sam@example.com") == 0
    again(site, google)
    assert events(operator) == ["unblocked", "signed_in"]


def test_exports_and_imports_are_recorded(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam = people["sam"]
    empty(sam)
    send(sam, "/categories", name="Hobby")
    forget(operator)
    file = get(sam, "/import-export/everything").data
    get(sam, "/import-export/export")
    get(sam, "/api/export")
    assert events(operator) == ["exported"] * 3
    code = code_in(preview(sam, file))
    # A preview is no event yet.
    assert events(operator) == ["exported"] * 3
    assert send(sam, "/import-export/everything/import", draft=code).status_code == 302
    assert events(operator) == ["exported"] * 3 + ["imported_everything"]
    forget(operator)
    fill(operator, EXPORT, 10)
    assert get(sam, "/api/export").status_code == 429
    for path in ("/", "/expenses", "/reports", "/settings"):
        get(sam, path)
    send(
        sam,
        "/expenses/new",
        date="2026-12-10",
        amount="1.00",
        category="Food",
        description="Snack",
    )
    assert events(operator) == []


def test_strangers_are_counted_and_not_named(
    site: Flask, google: FakeGoogle, operator: psycopg.Connection
) -> None:
    invite(operator, "welcome@example.com")
    google.google_id, google.email = "99", "stranger@example.com"
    for _ in range(3):
        sign_in(new_browser(site), google)
    google.google_id, google.email = "98", "Welcome@example.com"
    browser = new_browser(site)
    sign_in(browser, google)
    assert create(browser).status_code == 303
    rows = operator.execute(
        "SELECT day = (now() AT TIME ZONE 'UTC')::date, times "
        "FROM pennytrack.refused_strangers"
    ).fetchall()
    assert rows == [(True, 3)]
    for table in ("security_events", "refused_strangers"):
        query = f"SELECT t::text FROM pennytrack.{table} t"
        text = str(operator.execute(query.encode()).fetchall())
        assert "example.com" not in text and "'99'" not in text


def test_an_event_holds_a_time_a_kind_and_an_account(
    operator: psycopg.Connection,
) -> None:
    columns = operator.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'pennytrack' AND table_name = 'security_events'"
    )
    names = {name for (name,) in columns}
    assert names == {"id", "account_id", "kind", "happened_at"}


# Who sees them


def test_settings_show_the_newest_ones_in_the_member_s_time(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam, account = people["sam"], account_of(operator, "sam")
    send(sam, "/settings", currency_symbol="$", time_zone="Asia/Tokyo")
    forget(operator)
    operator.execute(
        "INSERT INTO pennytrack.security_events (account_id, kind, happened_at) "
        "SELECT %s, 'exported', now() - make_interval(hours => n) "
        "FROM generate_series(1, 30) n",
        [account],
    )
    operator.execute(
        "UPDATE pennytrack.security_events SET kind = 'signed_in', "
        "happened_at = date_trunc('day', now()) + interval '15 hours 4 minutes' "
        "WHERE id = (SELECT max(id) FROM pennytrack.security_events)"
    )
    page = get(sam, "/settings")
    found = re.findall(r"<li>([^<]*) <time[^>]*>([^<]*)</time>", page.text)
    assert len(found) == SHOWN == 20
    # 15:04 in UTC is four minutes after midnight in Tokyo.
    assert [time[-5:] for what, time in found if what == "Signed in"] == ["00:04"]
    assert "Kept for 90 days" in words(page)
    # The list scrolls, so it can be reached with the keyboard.
    assert 'aria-labelledby="activity-heading" tabindex="0"' in page.text
    operator.execute("DELETE FROM pennytrack.settings WHERE key = 'time_zone'")
    assert re.search(r"<time[^>]*>[^<]* UTC</time>", get(sam, "/settings").text)
    # Kim sees nothing of this.
    assert "Data downloaded" not in words(get(people["kim"], "/settings"))


def test_everything_has_all_of_them(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    operator.execute(
        "INSERT INTO pennytrack.security_events (account_id, kind) "
        "SELECT %s, 'signed_out' FROM generate_series(1, 30)",
        [account_of(operator, "sam")],
    )
    file = content_of(people["sam"])
    listed = [event["event"] for event in file["account"]["security_events"]]
    assert listed == events(operator)[::-1]
    assert len(listed) > 30 and listed[0] == "exported"
    assert file["account"]["security_events"][0].keys() == {"event", "happened_at"}
    assert str(account_of(operator, "sam")) not in json.dumps(file)


def test_the_operator_sees_no_address(
    people: dict[str, FlaskClient],
    google: FakeGoogle,
    site: Flask,
    operator: psycopg.Connection,
    command: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    google.google_id, google.email = "99", "stranger@example.com"
    sign_in(new_browser(site), google)
    capsys.readouterr()
    assert command("events") == 0
    printed = capsys.readouterr().out
    lines = printed.splitlines()
    assert "account_created" in lines[0]
    assert str(account_of(operator, "sam")) in printed
    assert "1 refused without an invitation" in printed
    assert lines[-1].startswith("DONE: 4 events shown, newest last.")
    assert "@" not in printed


def test_every_kind_has_words(operator: psycopg.Connection) -> None:
    row = operator.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'security_events_kind_check'"
    ).fetchone()
    assert row is not None
    assert set(re.findall(r"'(\w+)'", row[0])) == WORDS.keys()


# Nobody can change them


def test_the_website_can_only_add_two_kinds_for_its_account(
    hosted_database: str, people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam, kim = account_of(operator, "sam"), account_of(operator, "kim")
    add = b"INSERT INTO pennytrack.security_events (account_id, kind) VALUES (%s, %s)"
    refused: tuple[tuple[bytes, list], ...] = (
        (b"DELETE FROM pennytrack.security_events", []),
        (b"UPDATE pennytrack.security_events SET kind = 'exported'", []),
        (b"TRUNCATE pennytrack.security_events", []),
        (
            b"INSERT INTO pennytrack.security_events (account_id, kind, happened_at) "
            b"VALUES (%s, 'exported', '2020-01-01')",
            [sam],
        ),
        (add, [sam, "signed_in"]),
        (add, [sam, "account_deleted"]),
        (add, [kim, "exported"]),
        (b"SELECT * FROM pennytrack.refused_strangers", []),
        (b"DELETE FROM pennytrack.refused_strangers", []),
    )
    for query, values in refused:
        with psycopg.connect(hosted_database) as website:
            use_account(website, sam)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                website.execute(query, values)
    before = events(operator)
    with psycopg.connect(hosted_database) as website:
        use_account(website, sam)
        PostgresStorage(website, sam, for_change=True).note_event("exported")
    assert events(operator) == [*before, "exported"]


# Old ones


def test_old_events_go_with_the_next_one(
    site: Flask,
    google: FakeGoogle,
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
) -> None:
    """Of everybody, also of accounts that are gone."""

    def age(table: str, column: str, time: str) -> None:
        query = f"UPDATE pennytrack.{table} SET {column} = {column} - %s::interval"
        operator.execute(query.encode(), [time])

    gone = uuid.uuid4()
    operator.execute(
        "INSERT INTO pennytrack.security_events (account_id, kind) "
        "VALUES (%s, 'account_deleted')",
        [gone],
    )
    operator.execute(
        "INSERT INTO pennytrack.refused_strangers "
        "VALUES ((now() AT TIME ZONE 'UTC')::date, 5)"
    )
    age("security_events", "happened_at", "89 days")
    age("refused_strangers", "day", "89 days")
    again(site, google, "kim")

    def left(table: str) -> int:
        query = f"SELECT count(*) FROM pennytrack.{table}"
        row = operator.execute(query.encode()).fetchone()
        assert row is not None
        return int(row[0])

    assert (left("security_events"), left("refused_strangers")) == (6, 1)
    age("security_events", "happened_at", "1 day")
    age("refused_strangers", "day", "1 day")
    get(people["sam"], "/api/export")
    # Kim's sign-in is a day old, and Sam's export is new.
    assert (left("security_events"), left("refused_strangers")) == (2, 0)
    # A sign-in clears them away as well.
    age("security_events", "happened_at", "90 days")
    again(site, google)
    assert events(operator) == ["signed_in"]
    assert events(operator, "kim") == []


def test_signing_out_and_blocking_clear_old_ones_away_too(
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    command: Callable[..., int],
) -> None:
    kim = account_of(operator, "kim")
    old = (
        "INSERT INTO pennytrack.security_events (account_id, kind, happened_at) "
        "VALUES (%s, 'signed_in', now() - interval '90 days')"
    )
    for act, kind in (
        (lambda: send(people["sam"], "/sign-out"), "signed_out"),
        (lambda: command("block", "sam@example.com"), "blocked"),
        (lambda: command("unblock", "sam@example.com"), "unblocked"),
    ):
        forget(operator)
        operator.execute(old, [kim])
        act()
        assert (events(operator), events(operator, "kim")) == ([kind], [])


def test_the_events_of_a_deleted_account_stay(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    sam = account_of(operator, "sam")
    operator.execute("DELETE FROM pennytrack.accounts WHERE id = %s", [sam])
    rows = operator.execute(
        "SELECT count(*) FROM pennytrack.security_events WHERE account_id = %s", [sam]
    ).fetchone()
    assert rows == (2,)


def test_a_website_that_was_not_updated_yet_still_works(
    postgres_database: str,
) -> None:
    """The old functions keep their names and answers, forward and back."""
    google_id, email, code = "7", "old@example.com", b"x" * 32
    TOOL.forward(postgres_database)
    for direction in ("new", "old", "new"):
        with psycopg.connect(postgres_database, autocommit=True) as website:

            def ask(query: str, *values: object) -> object:
                row = website.execute(query.encode(), values).fetchone()  # noqa: B023
                assert row is not None
                return row[0]

            website.execute(
                "INSERT INTO pennytrack.invitations (email, expires_at) "
                "VALUES (%s, now() + interval '1 day') ON CONFLICT DO NOTHING",
                [email],
            )
            assert ask("SELECT pennytrack.is_invited(%s)", email) is True
            assert ask("SELECT pennytrack.is_invited(%s)", "no@example.com") is False
            account = ask("SELECT pennytrack.create_account(%s, %s)", google_id, email)
            assert ask("SELECT pennytrack.start_session(%s, %s)", account, code) is True
            website.execute("SELECT pennytrack.end_session(%s)", [code])
            assert ask("SELECT count(*) FROM pennytrack.sessions") == 0
        if direction == "new":
            while TOOL.stored_version(postgres_database) != "0009":
                TOOL.back(postgres_database)
        else:
            TOOL.forward(postgres_database)
