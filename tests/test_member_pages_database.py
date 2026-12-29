"""Members on the whole website: real sessions, real rules, real Postgres (FR-50).

They sign in through the made-up Google and use the pages as anybody would.
Nothing else says who they are.
"""

import io
import re
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from postgres import as_operator
from test_sign_in import BASE, create, get, new_browser, settings_for, sign_in

from pennytrack_hosted.__main__ import build_website
from pennytrack_hosted.sessions import signed_in_account

CSV = b"date,amount,category,description\n2026-12-02,3.50,Food,Made-up snack\n"


@pytest.fixture
def operator(hosted_database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(as_operator(hosted_database), autocommit=True) as connection:
        yield connection


@pytest.fixture
def site(hosted_database: str) -> Iterator[Flask]:
    app, database = build_website(settings_for(hosted_database))
    yield app
    database.close()


@pytest.fixture
def people(
    site: Flask, google: FakeGoogle, operator: psycopg.Connection
) -> dict[str, FlaskClient]:
    """Sam and Kim, each with an account and one expense of their own."""
    browsers = {}
    for number, name in enumerate(("sam", "kim")):
        operator.execute(
            "INSERT INTO pennytrack.invitations (email, expires_at) "
            "VALUES (%s, now() + interval '1 day')",
            [f"{name}@example.com"],
        )
        google.google_id, google.email = f"{number}", f"{name}@example.com"
        browsers[name] = new_browser(site)
        sign_in(browsers[name], google)
        assert create(browsers[name]).headers["Location"] == "/"
        add(browsers[name], f"Made-up by {name}")
    return browsers


def token(browser: FlaskClient) -> str:
    return get(browser, "/api/csrf-token").get_json()["csrf_token"]


def send(browser: FlaskClient, path: str, **fields: object) -> object:
    form = {"csrf_token": token(browser), **fields}
    return browser.post(path, data=form, base_url=BASE)


def add(browser: FlaskClient, words: str) -> None:
    form = {"date": "2026-12-10", "amount": "5.00", "category": "Food"}
    assert send(browser, "/expenses/new", **form, description=words).status_code == 302


def descriptions(browser: FlaskClient) -> list[str]:
    found = get(browser, "/api/expenses").get_json()["expenses"]
    return sorted(item["description"] for item in found)


def test_each_member_sees_their_own_everything(
    people: dict[str, FlaskClient],
) -> None:
    sam, kim = people["sam"], people["kim"]
    saved = send(sam, "/settings", currency_symbol="\u20ac", time_zone="Asia/Tokyo")
    assert saved.status_code == 303
    assert descriptions(sam) == ["Made-up by sam"]
    assert descriptions(kim) == ["Made-up by kim"]
    for path in (
        "/",
        "/expenses",
        "/reports",
        "/api/export",
        "/expenses/EXP-0001/edit",
    ):
        assert "by sam" not in get(kim, path).text
        assert "Account: kim@example.com" in get(kim, path).text or "/api/" in path
    assert get(kim, "/api/settings").get_json()["time_zone"] == "Australia/Melbourne"
    assert get(kim, "/api/settings").get_json()["currency_symbol"] == "$"
    # Sam's second expense has a number that Kim does not have.
    add(sam, "Second")
    for path in ("/expenses/EXP-0002/edit", "/api/expenses/EXP-0002"):
        assert get(sam, path).status_code == 200
        assert get(kim, path).status_code == 404


def test_many_requests_at_once_never_mix_members(
    site: Flask, people: dict[str, FlaskClient]
) -> None:
    """Two members share four connections, which are used again and again."""

    def copy(name: str) -> FlaskClient:
        browser = new_browser(site)
        for cookie in people[name]._cookies.values():
            browser.set_cookie(
                cookie.key, cookie.value, domain=cookie.domain, secure=True
            )
        return browser

    def look(turn: int) -> bool:
        name = ("sam", "kim")[turn % 2]
        browser = copy(name)
        page = get(browser, "/expenses").text
        return f"Account: {name}@example.com" in page and descriptions(browser) == [
            f"Made-up by {name}"
        ]

    with ThreadPoolExecutor(8) as crowd:
        assert all(crowd.map(look, range(80)))


def test_a_blocked_member_is_out_at_the_next_request(
    people: dict[str, FlaskClient], operator: psycopg.Connection
) -> None:
    form = {"csrf_token": token(people["sam"]), "description": "Too late"}
    form |= {"date": "2026-12-10", "amount": "5.00", "category": "Food"}
    operator.execute(
        "UPDATE pennytrack.accounts SET blocked_at = now() WHERE id = (SELECT "
        "account_id FROM pennytrack.google_identities WHERE email = 'sam@example.com')"
    )
    reply = people["sam"].post("/expenses/new", data=form, base_url=BASE)
    assert reply.status_code == 401
    assert get(people["sam"], "/api/expenses").status_code == 401
    assert descriptions(people["kim"]) == ["Made-up by kim"]
    row = operator.execute("SELECT count(*) FROM pennytrack.expenses").fetchone()
    assert row == (2,)


def preview(browser: FlaskClient) -> str:
    file = (io.BytesIO(CSV), "made-up.csv")
    reply = send(browser, "/import-export/preview", file=file)
    found = re.search(r'name="draft" value="([^"]+)"', reply.text)
    assert found is not None
    return found[1]


def test_a_previewed_import_belongs_to_one_member(
    people: dict[str, FlaskClient],
) -> None:
    sam, kim = people["sam"], people["kim"]
    code = preview(sam)
    # As many as anybody may keep, which must not push out Sam's.
    for _ in range(6):
        preview(kim)
    stolen = send(kim, "/import-export/import", draft=code)
    assert stolen.status_code == 400
    assert "Made-up snack" not in stolen.text
    assert descriptions(kim) == ["Made-up by kim"]
    assert send(sam, "/import-export/import", draft=code).status_code == 302
    assert descriptions(sam) == ["Made-up by sam", "Made-up snack"]


def test_without_a_member_there_is_no_account(site: Flask) -> None:
    with site.test_request_context("/"), pytest.raises(RuntimeError, match="Nobody"):
        signed_in_account()


def test_a_setting_is_saved_for_its_own_account_only(
    hosted_database: str, operator: psycopg.Connection, people: dict[str, FlaskClient]
) -> None:
    """The change of a new account goes through the same rules as all others."""
    _, database = build_website(settings_for(hosted_database))
    row = operator.execute("SELECT id FROM pennytrack.accounts LIMIT 1").fetchone()
    assert row is not None
    with database.for_account(row[0]) as storage:
        storage.save_setting("made-up", "yes")
        assert storage.get_setting("made-up") == "yes"
    with database.for_account(uuid.uuid4()) as stranger:
        assert stranger.get_setting("made-up") is None
    with database.without_account() as connection:
        look = "SELECT count(*) FROM pennytrack.settings"
        assert connection.execute(look).fetchone() == (0,)
    database.close()
