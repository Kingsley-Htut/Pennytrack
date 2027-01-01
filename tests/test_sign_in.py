"""Signing in with Google, by invitation only (FR-48, NFR-29, ADR 0036).

``fake_google.py`` stands in for Google and signs real answers, so PennyTrack's
checks run for real. ``test_sign_in_database.py`` does the same with Postgres.
"""

import logging
import re
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from fake_google import OTHER_KEY, FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from made_up_google import CLIENT_ID, CLIENT_SECRET, HEALTH_KEY, LIST_URL
from werkzeug.test import TestResponse

from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.google import SignInFailedError, read_identity
from pennytrack_hosted.sessions import Member, Use
from pennytrack_hosted.settings import HostedSettings
from pennytrack_hosted.sign_in import READING_SECONDS, return_address

ADDRESS = "pennytrack.example"
BASE = f"https://{ADDRESS}"
COOKIE = "__Host-pennytrack"
ZONE = "Australia/Melbourne"


class FakeAccounts:
    """Accounts and invitations in memory."""

    def __init__(self) -> None:
        self.invited: set[str] = set()
        self.accounts: dict[str, uuid.UUID] = {}
        self.settings: dict[tuple[uuid.UUID, str], str] = {}
        self.asleep = False
        self.keeps_settings = True

    def _wake(self) -> None:
        if self.asleep:
            raise StorageError("Made-up database trouble.")

    def sign_in(self, google_id: str, email: str) -> uuid.UUID | None:
        self._wake()
        return self.accounts.get(google_id)

    def is_invited(self, email: str) -> bool:
        self._wake()
        return email.lower() in self.invited

    def create(self, google_id: str, email: str) -> uuid.UUID | None:
        self._wake()
        if google_id not in self.accounts:
            if email.lower() not in self.invited:
                return None
            self.invited.remove(email.lower())
            self.accounts[google_id] = uuid.uuid4()
        return self.accounts[google_id]

    def save_setting(self, account_id: uuid.UUID, key: str, value: str) -> None:
        if not self.keeps_settings:
            raise StorageError("Made-up database trouble.")
        self.settings[account_id, key] = value


class FakeSessions:
    """Sessions in memory. Every code gets a new one when ``renew`` is set."""

    def __init__(self) -> None:
        self.kept: dict[bytes, uuid.UUID] = {}
        self.blocked: set[uuid.UUID] = set()
        self.asked = 0
        self.renew = False
        self.asleep = False

    def _wake(self) -> None:
        self.asked += 1
        if self.asleep:
            raise StorageError("Made-up database trouble.")

    def start(self, account_id: uuid.UUID, code_hash: bytes) -> bool:
        self._wake()
        if account_id in self.blocked:
            return False
        self.kept[code_hash] = account_id
        return True

    def use(self, code_hash: bytes, new_hash: bytes) -> Use | None:
        self._wake()
        account = self.kept.get(code_hash)
        if account is None:
            return None
        if self.renew:
            del self.kept[code_hash]
            self.kept[new_hash] = account
        return Use(Member(account, "sam@example.com"), self.renew)

    def end(self, code_hash: bytes) -> None:
        self._wake()
        self.kept.pop(code_hash, None)

    def replace(self, code_hash: bytes) -> None:
        self.end(code_hash)


@pytest.fixture
def store() -> FakeSessions:
    return FakeSessions()


@pytest.fixture
def accounts() -> FakeAccounts:
    return FakeAccounts()


def settings_for(database: str, deleted_list: str = LIST_URL) -> HostedSettings:
    secret = "0123456789abcdefghijklmnopqrstuv"
    return HostedSettings(
        ADDRESS,
        secret,
        database,
        CLIENT_ID,
        CLIENT_SECRET,
        deleted_list,
        HEALTH_KEY,
    )


@pytest.fixture
def app(accounts: FakeAccounts, store: FakeSessions, tmp_path: Path) -> Flask:
    settings = settings_for("postgresql://db.example/pennytrack")
    return create_hosted_app(
        settings,
        {"TESTING": True},
        open_storage=lambda: SqliteExpenseRepository(tmp_path / "test.db"),
        accounts=accounts,
        session_store=store,
    )


@pytest.fixture
def browser(app: Flask, google: FakeGoogle) -> FlaskClient:
    return new_browser(app)


def new_browser(app: Flask) -> FlaskClient:
    client = app.test_client()
    client.environ_base["HTTP_REFERER"] = f"{BASE}/"
    return client


def get(browser: FlaskClient, path: str) -> TestResponse:
    return browser.get(path, base_url=BASE)


def go_to_google(browser: FlaskClient) -> str:
    """Press the button. Return the address at Google."""
    reply = get(browser, "/sign-in")
    assert reply.status_code == 302
    return reply.headers["Location"]


def come_back(browser: FlaskClient, address: str) -> TestResponse:
    assert address.startswith(f"{BASE}/sign-in/callback?")
    return get(browser, address.removeprefix(BASE))


def sign_in(browser: FlaskClient, google: FakeGoogle) -> TestResponse:
    return come_back(browser, google.agree(go_to_google(browser)))


def create(browser: FlaskClient, **changes: str) -> TestResponse:
    """Press "Create account" on the page that is open."""
    page = get(browser, "/sign-in/new-account").get_data(as_text=True)
    found = re.search(r'name="csrf_token" value="([^"]+)"', page)
    form = {"csrf_token": found[1] if found else "", "time_zone": ZONE, **changes}
    return browser.post("/sign-in/new-account", data=form, base_url=BASE)


def kept(browser: FlaskClient) -> dict:
    """Return what the browser's signed cookie holds."""
    with browser.session_transaction(base_url=BASE) as session:
        return dict(session)


# The usual ways


def test_an_invited_person_reads_first_and_then_gets_an_account(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    reply = sign_in(browser, google)
    assert (reply.status_code, reply.headers["Location"]) == (
        303,
        "/sign-in/new-account",
    )
    page = get(browser, "/sign-in/new-account").get_data(as_text=True)
    for words in ("What is stored", "Who can read it", "Singapore", "30 days", "beta"):
        assert words in page
    assert "sam@example.com" in page
    assert accounts.accounts == {}
    reply = create(browser)
    assert (reply.status_code, reply.headers["Location"]) == (303, "/")
    assert list(accounts.accounts) == ["1000000000001"]
    assert accounts.invited == set()
    (account,) = accounts.accounts.values()
    assert accounts.settings == {(account, "time_zone"): ZONE}
    assert get(browser, "/").headers["Location"] == "/welcome"
    assert b"Your account is ready" in get(browser, "/welcome").data


@pytest.mark.parametrize("zone", ["", "Mars/Base", "../../etc/passwd", "a\x00b"])
def test_no_account_is_made_without_a_time_zone(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts, zone: str
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    reply = create(browser, time_zone=zone)
    assert reply.status_code == 400
    assert 'href="#time_zone">Choose your time zone from the list.' in reply.text
    assert "<title>Error: You are invited" in reply.text
    assert accounts.accounts == {}
    assert accounts.invited == {"sam@example.com"}
    assert create(browser).status_code == 303


def test_an_account_works_even_if_its_time_zone_was_not_saved(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    caplog: pytest.LogCaptureFixture,
) -> None:
    accounts.invited.add("sam@example.com")
    accounts.keeps_settings = False
    sign_in(browser, google)
    assert create(browser).headers["Location"] == "/"
    assert "time zone was not saved" in caplog.text
    assert "sam@example.com" not in caplog.text
    page = get(browser, "/welcome").text
    assert "PennyTrack does not know your time zone" in page
    assert 'href="/settings#time_zone"' in page


def test_a_member_is_recognised_by_google_s_id_with_another_address(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.accounts["1000000000001"] = uuid.uuid4()
    google.email = "new-address@example.com"
    assert sign_in(browser, google).headers["Location"] == "/"


def test_a_member_s_address_does_not_open_the_account_for_another_google_id(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.accounts["1000000000001"] = uuid.uuid4()
    google.google_id = "1000000000002"
    assert sign_in(browser, google).status_code == 403


def test_without_an_invitation_no_account_is_made(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("somebody-else@example.com")
    reply = sign_in(browser, google)
    assert reply.status_code == 403
    assert b"There is no invitation for this address" in reply.data
    assert b"sam@example.com" in reply.data
    assert get(browser, "/sign-in/new-account").status_code == 400
    assert create(browser).status_code == 400
    assert accounts.accounts == {}
    assert "sam@example.com" not in str(kept(browser))


def test_changing_one_s_mind_forgets_everything(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    assert "sam@example.com" in str(kept(browser))
    assert get(browser, "/").status_code == 200
    assert "sam@example.com" not in str(kept(browser))
    assert get(browser, "/sign-in/new-account").status_code == 400
    assert accounts.invited == {"sam@example.com"}


def test_an_invitation_that_is_taken_back_meanwhile_does_not_count(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    accounts.invited.clear()
    assert create(browser).status_code == 403
    assert accounts.accounts == {}


def test_reading_for_too_long_means_starting_again(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    with browser.session_transaction(base_url=BASE) as session:
        google_id, email, until = session["newcomer"]
    now = until - READING_SECONDS
    monkeypatch.setattr("pennytrack_hosted.sign_in.time.time", lambda: until - 1)
    assert get(browser, "/sign-in/new-account").status_code == 200
    assert until - now == 15 * 60
    monkeypatch.setattr("pennytrack_hosted.sign_in.time.time", lambda: until)
    assert create(browser).status_code == 400
    assert accounts.accounts == {}


def test_a_member_gets_to_the_pages_and_the_api(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.accounts["1000000000001"] = uuid.uuid4()
    sign_in(browser, google)
    assert get(browser, "/expenses").status_code == 200
    assert get(browser, "/api/expenses").get_json()["expenses"] == []


# What Google is asked for


def test_google_is_asked_for_the_least_and_in_the_safest_way(
    browser: FlaskClient,
) -> None:
    first, second = (parse_qs(urlsplit(go_to_google(browser)).query) for _ in "ab")
    assert set(first["scope"][0].split()) == {"openid", "email"}
    assert first["response_type"] == ["code"]
    assert first["redirect_uri"] == [f"{BASE}/sign-in/callback"]
    assert first["code_challenge_method"] == ["S256"]
    assert first["prompt"] == ["select_account"]
    assert "access_type" not in first
    for name in ("state", "nonce", "code_challenge"):
        assert len(first[name][0]) >= 20
        assert first[name] != second[name], name
    assert CLIENT_SECRET not in str(first)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("pennytrack.example", "https://pennytrack.example/sign-in/callback"),
        ("localhost:8000", "http://localhost:8000/sign-in/callback"),
        ("localhost.evil.example", "https://localhost.evil.example/sign-in/callback"),
    ],
)
def test_the_return_address_comes_from_the_settings(
    address: str, expected: str
) -> None:
    assert return_address(address) == expected


def test_the_return_address_ignores_what_a_request_says(browser: FlaskClient) -> None:
    headers = {"X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http"}
    path = "/sign-in?redirect_uri=https://evil.example&next=https://evil.example"
    reply = browser.get(path, base_url=BASE, headers=headers)
    assert "evil.example" not in reply.headers["Location"]


def test_a_request_to_google_never_waits_for_ever(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    assert len(google.timeouts) == 3
    assert all(google.timeouts)


# Forged and stolen answers


def test_an_answer_cannot_be_used_in_another_browser(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    app: Flask,
) -> None:
    accounts.invited.add("sam@example.com")
    stolen = google.agree(go_to_google(browser))
    victim = new_browser(app)
    for prepare in (False, True):
        if prepare:
            go_to_google(victim)
        reply = come_back(victim, stolen)
        assert reply.status_code == 400
        assert b"Please sign in again" in reply.data
    assert not any(address.endswith("/token") for address in google.asked)


def test_an_answer_works_once(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    answer = google.agree(go_to_google(browser))
    assert come_back(browser, answer).status_code == 303
    assert come_back(browser, answer).status_code == 400


@pytest.mark.parametrize(
    "query", ["", "?code=x", "?state=x", "?code=x&state=x", "?state=&code="]
)
def test_an_answer_that_nobody_asked_for_is_refused(
    browser: FlaskClient, google: FakeGoogle, query: str
) -> None:
    assert get(browser, f"/sign-in/callback{query}").status_code == 400
    assert google.asked == []


def test_a_code_of_another_attempt_is_refused(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts, app: Flask
) -> None:
    """An attacker's own code, put into the victim's attempt (PKCE stops it)."""
    accounts.accounts["1000000000001"] = uuid.uuid4()
    attacker = parse_qs(urlsplit(google.agree(go_to_google(new_browser(app)))).query)
    victim = parse_qs(urlsplit(google.agree(go_to_google(browser))).query)
    path = f"/sign-in/callback?state={victim['state'][0]}&code={attacker['code'][0]}"
    assert get(browser, path).status_code == 502


@pytest.mark.parametrize(
    "claims",
    [
        {"nonce": "another"},
        {"aud": "another.apps.googleusercontent.com"},
        {"iss": "https://evil.example"},
        {"exp": 1},
        {"email_verified": False},
        {"email_verified": "true"},
        {"email": "sam@example.com\nBcc: x@example.com"},
        {"email": "a" * 250 + "@example.com"},
        {"email": ""},
        {"email": None},
        {"sub": ""},
        {"sub": "x" * 256},
        {"sub": 5},
    ],
    ids=lambda claims: f"{next(iter(claims))}={str(next(iter(claims.values())))[:12]}",
)
def test_a_wrong_signed_answer_is_refused(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    claims: dict,
) -> None:
    accounts.invited.add("sam@example.com")
    accounts.accounts["1000000000001"] = uuid.uuid4()
    google.claims = claims
    reply = sign_in(browser, google)
    assert reply.status_code == 502
    assert b"Google could not sign you in" in reply.data


@pytest.mark.parametrize(
    "name", ["nonce", "aud", "iss", "exp", "sub", "email", "email_verified"]
)
def test_an_incomplete_signed_answer_is_refused(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts, name: str
) -> None:
    accounts.accounts["1000000000001"] = uuid.uuid4()
    google.missing = {name}
    assert sign_in(browser, google).status_code == 502


def test_an_answer_that_google_did_not_sign_is_refused(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.accounts["1000000000001"] = uuid.uuid4()
    google.key = OTHER_KEY
    assert sign_in(browser, google).status_code == 502
    google.algorithm = "none"
    assert sign_in(browser, google).status_code == 502
    google.with_signed_answer = False
    assert sign_in(browser, google).status_code == 502


def test_a_directory_that_names_another_company_is_refused(
    browser: FlaskClient, google: FakeGoogle
) -> None:
    google.issuer = "https://evil.example"
    assert get(browser, "/sign-in").status_code == 502


@pytest.mark.parametrize("claims", [None, {}])
def test_no_claims_are_no_identity(claims: dict | None) -> None:
    with pytest.raises(SignInFailedError):
        read_identity(claims)


def test_the_form_needs_its_token(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    assert create(browser, csrf_token="").status_code == 400
    assert create(browser, csrf_token="made-up").status_code == 400
    assert accounts.accounts == {}


def test_a_changed_cookie_is_worth_nothing(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    cookie = browser.get_cookie(COOKIE, domain=ADDRESS)
    assert cookie is not None
    changed = ("A" if cookie.value[5] != "A" else "B").join(
        (cookie.value[:5], cookie.value[6:])
    )
    browser.set_cookie(COOKIE, changed, domain=ADDRESS, secure=True)
    assert get(browser, "/sign-in/new-account").status_code == 400


def test_nothing_from_before_survives_signing_in(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    address = google.agree(go_to_google(browser))
    with browser.session_transaction(base_url=BASE) as session:
        session["planted"] = "by somebody else"
    come_back(browser, address)
    assert set(kept(browser)) == {"newcomer"}


# Trouble


def test_cancelling_at_google_is_no_error(
    browser: FlaskClient, google: FakeGoogle
) -> None:
    go_to_google(browser)
    reply = get(browser, "/sign-in/callback?error=access_denied&state=x")
    assert reply.status_code == 200
    assert b"You cancelled at Google" in reply.data
    assert b'href="/sign-in"' in reply.data


@pytest.mark.parametrize(
    "error",
    [
        requests.ConnectionError("private words"),
        requests.Timeout("private words"),
        OSError("no certificates"),
        ValueError("not JSON"),
    ],
)
def test_when_google_does_not_answer_there_is_a_clear_page(
    browser: FlaskClient, google: FakeGoogle, error: Exception
) -> None:
    google.broken = error
    assert get(browser, "/sign-in").status_code == 502
    google.broken = None
    address = google.agree(go_to_google(browser))
    google.broken = error
    assert come_back(browser, address).status_code == 502
    google.broken = None
    assert sign_in(browser, google).status_code == 403


def test_when_the_database_sleeps_there_is_a_clear_page(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    accounts.asleep = True
    reply = sign_in(browser, google)
    assert reply.status_code == 503
    assert b"PennyTrack is not ready yet" in reply.data
    accounts.asleep = False
    sign_in(browser, google)
    accounts.asleep = True
    assert create(browser).status_code == 503
    # The page is still there, so the person can press the button again.
    accounts.asleep = False
    assert create(browser).status_code == 303


def test_the_log_never_names_anyone(
    browser: FlaskClient,
    google: FakeGoogle,
    accounts: FakeAccounts,
    caplog: pytest.LogCaptureFixture,
) -> None:
    google.claims = {"email_verified": False}
    with caplog.at_level(logging.INFO):
        sign_in(browser, google)
        text = "error=made-up-error&error_description=sam@example.com"
        get(browser, f"/sign-in/callback?{text}")
        google.claims = {}
        sign_in(browser, google)
    assert "AddressNotVerified" in caplog.text
    for private in ("sam@example.com", "1000000000001", "made-up-token", CLIENT_SECRET):
        assert private not in caplog.text


def test_what_google_or_an_attacker_writes_is_shown_as_text(
    browser: FlaskClient, google: FakeGoogle
) -> None:
    google.email = "<script>alert(1)</script>@example.com"
    page = sign_in(browser, google).get_data(as_text=True)
    assert "&lt;script&gt;" in page
    assert "<script" not in page


# The pages


def test_every_page_of_signing_in_is_protected_and_not_kept(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    replies = [get(browser, "/"), get(browser, "/sign-in"), sign_in(browser, google)]
    replies.append(get(browser, "/sign-in/new-account"))
    for reply in replies:
        assert reply.headers["Cache-Control"] == "no-store"
        assert "form-action 'self'" in reply.headers["Content-Security-Policy"]
        assert reply.headers["X-Frame-Options"] == "DENY"
    style = get(browser, "/hosted-static/hosted.css")
    assert style.headers.get("Cache-Control") != "no-store"


def test_nothing_secret_or_from_google_is_in_the_cookie(
    browser: FlaskClient, google: FakeGoogle, accounts: FakeAccounts
) -> None:
    accounts.invited.add("sam@example.com")
    sign_in(browser, google)
    for private in ("made-up-token", CLIENT_SECRET, "id_token"):
        assert private not in str(kept(browser))
