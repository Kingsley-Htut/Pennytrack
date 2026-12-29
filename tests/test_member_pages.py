"""A member's day, Settings, account menu and first page (FR-51, FR-59).

SQLite and sessions in memory stand in for the database.
``test_member_pages_database.py`` uses the real ones.
"""

import datetime
import re
import uuid

import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from test_sessions import member
from test_sign_in import (
    BASE,
    FakeAccounts,
    accounts,
    app,
    browser,
    get,
    new_browser,
    sign_in,
    store,
)
from werkzeug.test import TestResponse

from pennytrack.web import create_app

__all__ = ["accounts", "app", "browser", "member", "store"]

# In Melbourne this is 2 am on New Year's Day.
NEW_YEAR = datetime.datetime(2026, 12, 31, 15, tzinfo=datetime.UTC)
EXPENSE = {
    "date": "2026-12-10",
    "amount": "12.50",
    "category": "Food",
    "description": "Made-up lunch",
}


@pytest.fixture(autouse=True)
def new_year(app: Flask) -> None:
    app.config["NOW"] = lambda: NEW_YEAR


def token(browser: FlaskClient) -> str:
    return get(browser, "/api/csrf-token").get_json()["csrf_token"]


def send(browser: FlaskClient, path: str, **fields: str) -> TestResponse:
    form = {"csrf_token": token(browser), **fields}
    return browser.post(path, data=form, base_url=BASE)


def save(browser: FlaskClient, symbol: str, zone: str) -> TestResponse:
    return send(browser, "/settings", currency_symbol=symbol, time_zone=zone)


def add_expense(browser: FlaskClient) -> None:
    assert send(browser, "/expenses/new", **EXPENSE).status_code == 302


def chosen(page: str) -> list[str]:
    return re.findall(r'<option value="([^"]*)"[^>]* selected>', page)


# The day


@pytest.mark.parametrize(
    ("zone", "day", "month"),
    [
        ("Australia/Melbourne", "2027-01-01", "January 2027"),
        ("America/New_York", "2026-12-31", "December 2026"),
    ],
)
def test_today_and_this_month_follow_the_time_zone(
    member: FlaskClient, zone: str, day: str, month: str
) -> None:
    add_expense(member)
    assert save(member, "$", zone).status_code == 303
    assert f'value="{day}"' in get(member, "/expenses/new").text
    assert f'<p class="eyebrow">{month}</p>' in get(member, "/").text
    assert get(member, "/api/budgets").get_json()["month"] == day[:7]
    reply = member.post(
        "/api/budgets",
        json={"category": None, "amount": "100.00"},
        headers={"X-CSRFToken": token(member)},
        base_url=BASE,
    )
    assert reply.get_json()["effective_from"] == day[:7]


def test_one_request_has_one_day(member: FlaskClient, app: Flask) -> None:
    """A page that is made at midnight must not mix two days."""
    add_expense(member)
    save(member, "$", "Australia/Melbourne")
    asked = []

    def now() -> datetime.datetime:
        asked.append(1)
        return NEW_YEAR + datetime.timedelta(days=40 * len(asked))

    app.config["NOW"] = now
    for path in ("/", "/reports", "/settings", "/budgets"):
        asked.clear()
        assert get(member, path).status_code == 200
        assert len(asked) == 1, path


def test_without_a_time_zone_the_day_is_utc_and_the_page_says_so(
    member: FlaskClient,
) -> None:
    add_expense(member)
    page = get(member, "/").text
    assert "December 2026" in page
    assert "PennyTrack does not know your time zone" in page
    assert 'href="/settings#time_zone"' in page
    assert get(member, "/api/settings").get_json()["time_zone"] is None
    save(member, "$", "Asia/Calcutta")
    assert "does not know your time zone" not in get(member, "/").text
    assert get(member, "/api/settings").get_json()["time_zone"] == "Asia/Kolkata"


# Settings


def test_settings_show_what_is_saved(member: FlaskClient) -> None:
    page = get(member, "/settings").text
    assert chosen(page) == []
    assert "PennyTrack uses the day in UTC until you choose one." in page
    assert save(member, "\u20ac", "Australia/Melbourne").headers["Location"] == (
        "/settings"
    )
    page = get(member, "/settings").text
    assert "Your settings are saved." in page
    assert chosen(page) == ["Australia/Melbourne"]
    assert "It is Friday 1 January 2027 there now." in page
    assert "Amounts look like \u20ac1,234.50." in page


@pytest.mark.parametrize(
    ("symbol", "zone", "wrong"),
    [
        ("12", "Australia/Melbourne", ["currency_symbol"]),
        ("\u20ac", "Mars/Base", ["time_zone"]),
        ("", "", ["currency_symbol", "time_zone"]),
    ],
)
def test_a_mistake_saves_neither_setting(
    member: FlaskClient, symbol: str, zone: str, wrong: list[str]
) -> None:
    save(member, "$", "Asia/Singapore")
    reply = save(member, symbol, zone)
    assert reply.status_code == 400
    assert re.findall(r'<li><a href="#(\w+)">', reply.text) == wrong
    assert reply.text.count('aria-invalid="true"') == len(wrong)
    assert f'name="currency_symbol" value="{symbol}"' in reply.text
    kept = get(member, "/api/settings").get_json()
    assert (kept["currency_symbol"], kept["time_zone"]) == ("$", "Asia/Singapore")


def test_settings_need_the_form_s_token(member: FlaskClient) -> None:
    form = {"currency_symbol": "X", "time_zone": "UTC", "csrf_token": "made-up"}
    assert member.post("/settings", data=form, base_url=BASE).status_code == 400
    assert get(member, "/api/settings").get_json()["currency_symbol"] == "$"


# A new account


def test_a_new_account_starts_with_ways_to_begin(member: FlaskClient) -> None:
    assert get(member, "/").headers["Location"] == "/welcome"
    page = get(member, "/welcome").text
    assert "Your account is ready" in page
    assert 'href="/expenses/new">Add your first expense' in page
    assert 'href="/import-export">Import a file' in page
    # Made-up expenses come with a later step.
    assert "made-up" not in page
    # The dashboard of a month can be asked for.
    assert get(member, "/?month=2026-12").status_code == 200
    add_expense(member)
    assert get(member, "/").status_code == 200
    assert get(member, "/welcome").headers["Location"] == "/"


def test_a_budget_is_a_beginning_too(member: FlaskClient) -> None:
    reply = member.post(
        "/api/budgets",
        json={"category": None, "amount": "100.00"},
        headers={"X-CSRFToken": token(member)},
        base_url=BASE,
    )
    assert reply.status_code == 200
    assert get(member, "/").status_code == 200


# The account menu


def test_every_page_of_a_member_has_the_account_menu(member: FlaskClient) -> None:
    add_expense(member)
    for path in (
        "/",
        "/expenses",
        "/expenses/new",
        "/expenses/EXP-0001/edit",
        "/budgets",
        "/reports",
        "/categories",
        "/import-export",
        "/settings",
        "/nope",
        "/expenses/EXP-0099/edit",
    ):
        page = get(member, path).text
        assert page.count('class="account-menu"') == 1, path
        assert 'aria-label="Account: sam@example.com"' in page
        assert re.search(r'action="/sign-out">\s*<input type="hidden" name="csrf', page)


def test_visitors_and_the_mac_app_have_no_account_menu(
    app: Flask, google: FakeGoogle, tmp_path: object
) -> None:
    for path in ("/", "/expenses", "/nope", "/signed-out"):
        assert "account-menu" not in get(new_browser(app), path).text
    local = create_app(f"{tmp_path}/mac.db").test_client()
    for path in ("/", "/settings", "/nope"):
        page = local.get(path, base_url="http://localhost").text
        assert "account-menu" not in page and "hosted" not in page
        assert "time zone" not in page.lower()


def test_an_address_is_shown_as_text(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts, app: Flask
) -> None:
    google.email = '"><b>x</b>@example.com'
    accounts.accounts[google.google_id] = uuid.uuid4()
    sign_in(browser, google)
    assert "<b>x</b>" not in get(browser, "/expenses").text
