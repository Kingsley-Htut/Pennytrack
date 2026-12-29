"""Staying signed in and signing out, in the browser (FR-49, NFR-29, ADR 0036).

The sessions are kept in memory here. ``test_sessions_database.py`` checks the
time limits and the renewal, which Postgres decides.
"""

import hashlib
import re
import uuid

import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from test_sign_in import (
    ADDRESS,
    BASE,
    FakeAccounts,
    FakeSessions,
    accounts,
    app,
    browser,
    get,
    kept,
    new_browser,
    sign_in,
    store,
)
from werkzeug.test import TestResponse

from pennytrack_hosted.sessions import COOKIE, fingerprint

__all__ = ["accounts", "app", "browser", "store"]


@pytest.fixture
def member(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> FlaskClient:
    """The browser of someone who is signed in."""
    accounts.accounts[google.google_id] = uuid.uuid4()
    assert sign_in(browser, google).headers["Location"] == "/"
    return browser


def cookie(browser: FlaskClient) -> str | None:
    found = browser.get_cookie(COOKIE, domain=ADDRESS)
    return None if found is None else found.value


def code_in(browser: FlaskClient) -> str:
    value = cookie(browser)
    assert value is not None
    return value.rpartition(".")[0]


def give(browser: FlaskClient, value: str) -> None:
    browser.set_cookie(COOKIE, value, domain=ADDRESS, secure=True)


def is_member(browser: FlaskClient) -> bool:
    return b"Account: sam@example.com" in get(browser, "/expenses").data


def sign_out(browser: FlaskClient, **changes: str) -> TestResponse:
    """Press "Sign out" in the account menu."""
    page = get(browser, "/expenses").get_data(as_text=True)
    found = re.search(r'name="csrf_token" value="([^"]+)"', page)
    form = {"csrf_token": found[1] if found else "", **changes}
    return browser.post("/sign-out", data=form, base_url=BASE)


# Staying signed in


def test_a_member_stays_signed_in(member: FlaskClient) -> None:
    for _ in range(3):
        page = get(member, "/expenses")
        assert page.status_code == 200
        assert b"sam@example.com" in page.data


def test_the_pages_close_with_the_session(
    member: FlaskClient, store: FakeSessions
) -> None:
    assert get(member, "/expenses").status_code == 200
    assert get(member, "/api/expenses").status_code == 200
    store.kept.clear()
    assert get(member, "/api/expenses").status_code == 401
    assert b"Add expense" not in get(member, "/expenses").data


def test_the_cookie_is_protected_and_ends_with_the_browser(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.accounts[google.google_id] = uuid.uuid4()
    lines = sign_in(browser, google).headers.getlist("Set-Cookie")
    (line,) = [line for line in lines if line.startswith(f"{COOKIE}=")]
    assert COOKIE.startswith("__Host-")
    assert set(line.split("; ")[1:]) == {"Secure", "HttpOnly", "Path=/", "SameSite=Lax"}


def test_the_code_is_long_random_and_never_kept(
    member: FlaskClient, store: FakeSessions, google: FakeGoogle
) -> None:
    code = code_in(member)
    assert len(code) == 43
    assert list(store.kept) == [hashlib.sha256(code.encode()).digest()]
    assert code not in str(kept(member))
    assert code not in get(member, "/").get_data(as_text=True)


def test_each_sign_in_gets_its_own_code_and_ends_the_one_before(
    member: FlaskClient, google: FakeGoogle, store: FakeSessions, app: Flask
) -> None:
    before = cookie(member)
    assert before is not None
    sign_in(member, google)
    assert cookie(member) != before
    assert len(store.kept) == 1
    thief = new_browser(app)
    give(thief, before)
    assert not is_member(thief)


def test_two_browsers_have_separate_sessions(
    member: FlaskClient, google: FakeGoogle, store: FakeSessions, app: Flask
) -> None:
    phone = new_browser(app)
    sign_in(phone, google)
    assert len(store.kept) == 2
    sign_out(member)
    assert is_member(phone)
    assert not is_member(member)


def test_a_new_code_replaces_the_old_one(
    member: FlaskClient, store: FakeSessions
) -> None:
    store.renew = True
    codes = {code_in(member)}
    for _ in range(4):
        assert is_member(member)
        codes.add(code_in(member))
    assert len(codes) == 5


def test_one_page_asks_the_database_once(
    member: FlaskClient, store: FakeSessions
) -> None:
    for path in ("/", "/expenses", "/settings", "/api/reports", "/signed-out"):
        store.asked = 0
        get(member, path)
        assert store.asked == 1, path


@pytest.mark.parametrize("path", ["/", "/expenses", "/api/expenses"])
def test_an_ended_session_is_looked_up_at_most_once(
    member: FlaskClient, store: FakeSessions, path: str
) -> None:
    store.kept.clear()
    store.asked = 0
    get(member, path)
    assert store.asked <= 1


# Codes that are worth nothing


def test_a_made_up_code_never_reaches_the_database(
    browser: FlaskClient, store: FakeSessions
) -> None:
    for value in ("", "x", "a.b", "x" * 3900, f"{'A' * 43}.{'B' * 43}", "\u00e4.x"):
        give(browser, value)
        assert b"Know where your money went" in get(browser, "/").data
        assert get(browser, "/expenses").status_code == 401
    assert store.asked == 0


def test_a_changed_code_is_refused(member: FlaskClient, store: FakeSessions) -> None:
    value = cookie(member)
    assert value is not None
    store.asked = 0
    for place in (0, 20, 50, len(value) - 1):
        other = "A" if value[place] != "A" else "B"
        give(member, value[:place] + other + value[place + 1 :])
        # The last letter of a signature can hold bits that mean nothing, so
        # only the outcome counts: either refused, or the very same code.
        if is_member(member):
            assert place == len(value) - 1
    assert store.asked <= 1


def test_the_cookie_for_forms_signs_nobody_in(member: FlaskClient, app: Flask) -> None:
    other = new_browser(app)
    get(member, "/expenses")
    forms = member.get_cookie("__Host-pennytrack", domain=ADDRESS)
    assert forms is not None
    other.set_cookie(forms.key, forms.value, domain=ADDRESS, secure=True)
    assert not is_member(other)
    give(other, forms.value)
    assert not is_member(other)


def test_a_session_planted_before_signing_in_is_gone_afterwards(
    member: FlaskClient, google: FakeGoogle, accounts: FakeAccounts, app: Flask
) -> None:
    """An attacker puts their own session into the victim's browser."""
    planted = cookie(member)
    assert planted is not None
    victim = new_browser(app)
    give(victim, planted)
    accounts.accounts["victim"] = uuid.uuid4()
    google.google_id = "victim"
    sign_in(victim, google)
    assert cookie(victim) != planted
    assert is_member(victim)
    assert not is_member(member)


# Signing out


def test_signing_out_ends_the_session_everywhere_it_was_copied(
    member: FlaskClient, store: FakeSessions, app: Flask
) -> None:
    copied = cookie(member)
    assert copied is not None
    reply = sign_out(member)
    assert (reply.status_code, reply.headers["Location"]) == (303, "/signed-out")
    assert store.kept == {}
    assert cookie(member) is None
    assert kept(member) == {}
    assert b"You are signed out" in get(member, "/signed-out").data
    thief = new_browser(app)
    give(thief, copied)
    assert not is_member(thief)


def test_signing_out_needs_the_form_s_token(member: FlaskClient) -> None:
    assert sign_out(member, csrf_token="").status_code == 400
    assert sign_out(member, csrf_token="made-up").status_code == 400
    assert get(member, "/sign-out").status_code == 405
    assert is_member(member)


def test_signing_out_twice_is_no_problem(member: FlaskClient, app: Flask) -> None:
    page = get(member, "/expenses").get_data(as_text=True)
    found = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert found is not None
    sign_out(member)
    # Another tab, with the page from before.
    reply = member.post("/sign-out", data={"csrf_token": found[1]}, base_url=BASE)
    assert reply.status_code in (303, 400)
    assert not is_member(member)


def test_a_member_is_not_told_that_they_are_signed_out(member: FlaskClient) -> None:
    assert get(member, "/signed-out").headers["Location"] == "/"


def test_when_the_database_sleeps_signing_out_is_honest(
    member: FlaskClient, store: FakeSessions
) -> None:
    page = get(member, "/expenses").get_data(as_text=True)
    found = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert found is not None
    store.asleep = True
    form = {"csrf_token": found[1]}
    reply = member.post("/sign-out", data=form, base_url=BASE)
    assert reply.status_code == 503
    assert b"You are still signed in" in reply.data
    store.asleep = False
    assert is_member(member)


# Sessions that end


@pytest.mark.parametrize("path", ["/", "/expenses", "/signed-out"])
def test_a_session_that_ended_is_explained_once(
    member: FlaskClient, store: FakeSessions, path: str
) -> None:
    store.kept.clear()
    reply = get(member, path)
    if path == "/signed-out":
        assert b"You are signed out" in reply.data
    else:
        assert reply.status_code == 401
        assert b"Welcome back" in reply.data
        assert b"Everything you saved is still there" in reply.data
        assert b'href="/sign-in"' in reply.data
    assert cookie(member) is None
    assert b"Know where your money went" in get(member, "/").data


def test_an_ended_session_answers_the_api_in_its_own_format(
    member: FlaskClient, store: FakeSessions
) -> None:
    store.kept.clear()
    reply = get(member, "/api/expenses")
    assert reply.status_code == 401
    assert reply.get_json()["error"]["status"] == 401


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_sleeping_database_says_that_nothing_was_saved(
    member: FlaskClient, store: FakeSessions, method: str
) -> None:
    store.asleep = True
    store.asked = 0
    reply = member.open("/expenses/new", method=method, base_url=BASE)
    assert reply.status_code == 503
    assert "it was not saved" in reply.text
    # A page can be asked for again, but a form cannot be sent again from here.
    assert ('href="/expenses/new">Try again' in reply.text) == (method == "GET")
    assert store.asked == 1
    reply = member.open("/api/expenses", method=method, base_url=BASE)
    assert reply.status_code == 503
    assert reply.get_json()["error"]["title"] == "Database unavailable"


def test_an_unknown_address_works_with_a_sleeping_database(
    member: FlaskClient, store: FakeSessions
) -> None:
    assert b"Account: sam@example.com" in get(member, "/nope").data
    store.asleep = True
    reply = get(member, "/nope")
    assert reply.status_code == 404
    assert b"Account:" not in reply.data


def test_a_sleeping_database_signs_nobody_out(
    member: FlaskClient, store: FakeSessions
) -> None:
    store.asleep = True
    for path in ("/", "/expenses", "/signed-out"):
        reply = get(member, path)
        assert reply.status_code == 503, path
        assert b"PennyTrack is not ready yet" in reply.data
    store.asleep = False
    assert is_member(member)


# Blocked


def test_a_blocked_account_cannot_sign_in(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    store: FakeSessions,
) -> None:
    account = uuid.uuid4()
    accounts.accounts[google.google_id] = account
    store.blocked.add(account)
    reply = sign_in(browser, google)
    assert reply.status_code == 403
    assert b"Your access has been stopped" in reply.data
    assert b'href="/sign-in"' not in reply.data
    assert cookie(browser) is None
    assert not is_member(browser)


# Headers


def test_pages_of_members_are_not_kept_by_the_browser(member: FlaskClient) -> None:
    for reply in (
        get(member, "/expenses"),
        sign_out(member),
        get(member, "/signed-out"),
    ):
        assert reply.headers["Cache-Control"] == "no-store"


def test_a_fingerprint_is_sha_256() -> None:
    assert fingerprint("made-up") == hashlib.sha256(b"made-up").digest()
