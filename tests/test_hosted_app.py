"""The hosted edition: closed by default, its own address, nothing from a Mac.

These tests give it a temporary SQLite database, and say who is signed in through
``create_hosted_app()``. ``test_member_pages_database.py`` uses the real ones.
"""

import datetime
import io
import logging
import re
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from made_up_google import CLIENT_ID, CLIENT_SECRET, HEALTH_KEY, LIST_URL

from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack_hosted.app import LIVE_PATH, create_hosted_app
from pennytrack_hosted.postgres_storage import AccountDetails
from pennytrack_hosted.security import (
    LIVE_ENDPOINT,
    PUBLIC_ENDPOINTS,
    SHARED_ENDPOINTS,
    SIGN_IN_MESSAGE,
)
from pennytrack_hosted.sessions import Member
from pennytrack_hosted.settings import HostedSettings

ADDRESS = "pennytrack.example"
BASE = f"https://{ADDRESS}"
SETTINGS = HostedSettings(
    ADDRESS,
    "0123456789abcdefghijklmnopqrstuv",
    "postgresql://db.example/pennytrack",
    CLIENT_ID,
    CLIENT_SECRET,
    LIST_URL,
    HEALTH_KEY,
)
SAM = Member(uuid.uuid4(), "sam@example.com")
MAC_ONLY = {"backups", "desktop_pages", "import_1_0"}
MAC_WORDS = (
    "this computer",
    "on this mac",
    "finder",
    "terminal",
    "pennytrack 1.0",
    "backed up",
    "database file",
    "data folder",
)
EXPENSE = {
    "date": "2026-12-10",
    "amount": "12.50",
    "category": "Food",
    "description": "Made-up lunch",
}
CSV = b"date,amount,category,description\n2026-12-02,3.50,Food,Made-up snack\n"


class StandIn(SqliteExpenseRepository):
    """SQLite instead of Postgres, for pages that do not depend on which it is."""

    def account_details(self) -> AccountDetails:
        created = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)
        return AccountDetails("sam@example.com", "10", created, (), ())


def build(tmp_path: Path, *, signed_in: bool = True, **config: object) -> Flask:
    return create_hosted_app(
        SETTINGS,
        {"TESTING": True, **config},
        open_storage=lambda: StandIn(tmp_path / "test.db"),
        current_member=lambda: SAM if signed_in else None,
    )


def client_for(app: Flask) -> FlaskClient:
    client = app.test_client()
    client.environ_base["HTTP_REFERER"] = f"{BASE}/"
    return client


@pytest.fixture
def member(tmp_path: Path) -> FlaskClient:
    """A signed-in member's browser, with one expense stored."""
    client = client_for(build(tmp_path, WTF_CSRF_ENABLED=False))
    reply = client.post("/api/expenses", json=EXPENSE, base_url=BASE)
    assert reply.status_code == 201
    return client


def addresses(app: Flask) -> list[tuple[str, str, str]]:
    """Return every route as (method, address, endpoint)."""
    found = []
    for rule in app.url_map.iter_rules():
        path = rule.rule.replace("<expense_id>", "EXP-0001")
        file = "hosted.css" if rule.endpoint == "sign_in.static" else "css/base.css"
        path = path.replace("<path:filename>", file)
        for method in sorted(rule.methods or ()):
            found.append((method, path, rule.endpoint))
    return found


# Closed by default


def test_every_page_is_closed_unless_it_is_public(
    tmp_path: Path, google: FakeGoogle
) -> None:
    app = build(tmp_path, signed_in=False)
    client = client_for(app)
    checked = 0
    for method, path, endpoint in addresses(app):
        reply = client.open(path, method=method, base_url=BASE)
        if endpoint in SHARED_ENDPOINTS:
            assert reply.status_code == 200, (method, path)
        elif endpoint in PUBLIC_ENDPOINTS:
            # The steps of signing in (test_sign_in.py).
            assert reply.status_code != 401, (method, path)
        elif endpoint == "pages.dashboard" and method != "OPTIONS":
            assert reply.status_code == 200
            assert b"Dashboard" not in reply.data
        else:
            assert reply.status_code == 401, (method, path)
            checked += 1
    assert checked > 50
    assert not (tmp_path / "test.db").exists()


def test_only_shared_files_and_the_steps_of_signing_in_are_public() -> None:
    assert SHARED_ENDPOINTS == {"static", "favicon", "live", "sign_in.static"}
    steps = {"start", "callback", "new_account", "create_account"}
    steps |= {"sign_out", "signed_out", "account_deleted"}
    steps = {f"sign_in.{step}" for step in steps}
    # It asks for a key of its own (test_health.py).
    assert PUBLIC_ENDPOINTS == SHARED_ENDPOINTS | steps | {"database_health"}


def test_nobody_is_signed_in_unless_a_caller_says_so() -> None:
    client = client_for(create_hosted_app(SETTINGS))
    assert client.get("/expenses", base_url=BASE).status_code == 401
    assert client.get("/api/expenses", base_url=BASE).status_code == 401
    page = client.get("/", base_url=BASE).get_data(as_text=True)
    assert "Know where your money went" in page


def test_a_new_page_is_closed_until_it_is_opened_on_purpose(tmp_path: Path) -> None:
    app = build(tmp_path, signed_in=False)
    app.add_url_rule("/new-page", "new_page", lambda: "made-up words")
    reply = client_for(app).get("/new-page", base_url=BASE)
    assert reply.status_code == 401
    assert b"made-up words" not in reply.data


def test_a_closed_page_explains_itself_without_the_menu(tmp_path: Path) -> None:
    client = client_for(build(tmp_path, signed_in=False))
    page = client.get("/expenses", base_url=BASE).get_data(as_text=True)
    assert "This page is only for people with an account." in page
    assert 'href="/sign-in"' in page
    assert 'href="/expenses"' not in page
    assert "Add expense" not in page


def test_the_api_refuses_in_its_usual_format(tmp_path: Path) -> None:
    client = client_for(build(tmp_path, signed_in=False))
    reply = client.get("/api/expenses", base_url=BASE)
    assert reply.status_code == 401
    assert reply.get_json() == {
        "error": {"status": 401, "title": "Sign-in needed", "message": SIGN_IN_MESSAGE}
    }


@pytest.mark.parametrize("path", ["/nope", "/api/nope"])
def test_an_address_that_does_not_exist_is_not_found(tmp_path: Path, path: str) -> None:
    client = client_for(build(tmp_path, signed_in=False))
    assert client.get(path, base_url=BASE).status_code == 404


# Its own address


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "localhost",
        "evil.example",
        f"{ADDRESS}.evil.example",
        f"evil.{ADDRESS}",
        f"{ADDRESS}:8000",
        "",
    ],
)
def test_every_other_address_is_refused(tmp_path: Path, host: str) -> None:
    client = client_for(build(tmp_path))
    reply = client.get("/", base_url=BASE, headers={"Host": host})
    assert reply.status_code == 400
    assert not (tmp_path / "test.db").exists()


def test_a_forwarded_host_is_not_believed(tmp_path: Path) -> None:
    client = client_for(build(tmp_path))
    headers = {"Host": "evil.example", "X-Forwarded-Host": ADDRESS}
    assert client.get("/", base_url=BASE, headers=headers).status_code == 400


def test_the_sign_of_life_needs_no_storage_sign_in_or_name() -> None:
    client = create_hosted_app(SETTINGS).test_client()
    for host in (ADDRESS, "127.0.0.1:8000", "a-name-of-the-host-s-own"):
        reply = client.get(LIVE_PATH, headers={"Host": host})
        assert reply.status_code == 200
        assert reply.get_json() == {"status": "ok"}


# Nothing from a Mac


def test_only_the_mac_pages_are_missing(tmp_path: Path) -> None:
    local = {
        rule.endpoint for rule in create_app(tmp_path / "a.db").url_map.iter_rules()
    }
    hosted = {rule.endpoint for rule in build(tmp_path).url_map.iter_rules()}
    missing = local - hosted
    own = PUBLIC_ENDPOINTS - {"static", "favicon"} | {"member.welcome"}
    own |= {"everything.preview", "everything.confirm"}
    own |= {"made_up.add", "made_up.ask", "made_up.remove"}
    own |= {"leaving.question", "leaving.delete"}
    assert hosted - local == own
    assert LIVE_ENDPOINT in hosted
    assert {endpoint.split(".")[0] for endpoint in missing} == MAC_ONLY
    assert not {endpoint for endpoint in hosted if endpoint.split(".")[0] in MAC_ONLY}


def test_every_page_works_and_says_nothing_about_a_mac(
    member: FlaskClient, tmp_path: Path
) -> None:
    app = member.application
    seen = 0
    for method, path, endpoint in addresses(app):
        # Someone who is signing in has no pages yet (test_sign_in.py).
        if method != "GET" or endpoint == "static" or "sign_in" in endpoint:
            continue
        reply = member.get(path, base_url=BASE)
        if path == "/health/database":
            # Only for the operator, with a key (test_health.py).
            assert reply.status_code == 404
            continue
        if path == "/welcome":
            # Only for an account with nothing in it (test_member_pages.py).
            assert reply.headers["Location"] == "/"
            continue
        if path == "/made-up-data/remove":
            # Only for an account with some of it (test_made_up_data.py).
            assert reply.headers["Location"] == "/settings"
            continue
        assert reply.status_code == 200, path
        if not reply.content_type.startswith(("text/html", "application/json")):
            continue
        body = reply.get_data(as_text=True)
        for words in (*MAC_WORDS, str(tmp_path).lower(), "test.db"):
            assert words not in body.lower(), (path, words)
        for link in re.findall(r'(?:href|action)="(/[^"#?]*)', body):
            assert member.get(link, base_url=BASE).status_code != 404, (path, link)
        seen += 1
    assert seen > 20


def test_an_import_names_no_file_and_makes_none(
    member: FlaskClient, tmp_path: Path
) -> None:
    reply = member.post(
        "/api/import", data={"file": (io.BytesIO(CSV), "a.csv")}, base_url=BASE
    )
    assert reply.status_code == 200
    assert reply.get_json() == {"imported": 1, "ids": ["EXP-0002"]}
    assert [path.name for path in tmp_path.iterdir()] == ["test.db"]


def test_an_import_with_only_duplicates_adds_nothing(member: FlaskClient) -> None:
    for expected in (1, 0):
        file = {"file": (io.BytesIO(CSV), "a.csv")}
        reply = member.post("/api/import", data=file, base_url=BASE)
        assert reply.get_json()["imported"] == expected


def test_an_export_is_a_download(member: FlaskClient) -> None:
    reply = member.get("/import-export/export", base_url=BASE)
    assert reply.headers["Content-Disposition"].startswith("attachment")
    assert b"Made-up lunch" in reply.data


# Cookies, forms and headers


def token(client: FlaskClient) -> str:
    return client.get("/api/csrf-token", base_url=BASE).get_json()["csrf_token"]


def test_the_cookie_is_protected(tmp_path: Path) -> None:
    client = client_for(build(tmp_path))
    cookie = client.get("/api/csrf-token", base_url=BASE).headers["Set-Cookie"]
    assert cookie.startswith("__Host-pennytrack=")
    parts = cookie.split("; ")
    assert {"Secure", "HttpOnly", "SameSite=Lax", "Path=/"} <= set(parts)
    assert "Domain" not in cookie


def add_expense(client: FlaskClient, form_token: str, **headers: str) -> int:
    form = {**EXPENSE, "csrf_token": form_token}
    reply = client.post("/expenses/new", data=form, base_url=BASE, headers=headers)
    return reply.status_code


def test_a_form_works_over_https(tmp_path: Path) -> None:
    client = client_for(build(tmp_path))
    assert add_expense(client, token(client)) == 302


def test_a_form_works_behind_the_host_s_proxy(tmp_path: Path) -> None:
    client = client_for(build(tmp_path))
    form = {**EXPENSE, "csrf_token": token(client)}
    reply = client.post(
        "/expenses/new",
        data=form,
        base_url=f"http://{ADDRESS}",
        headers={"X-Forwarded-Proto": "https", "Cookie": session_cookie(client)},
    )
    assert reply.status_code == 302


def session_cookie(client: FlaskClient) -> str:
    cookie = client.get_cookie("__Host-pennytrack", domain=ADDRESS)
    assert cookie is not None
    return f"{cookie.key}={cookie.value}"


def test_a_form_without_a_token_or_from_elsewhere_is_refused(tmp_path: Path) -> None:
    client = client_for(build(tmp_path))
    good = token(client)
    del client.environ_base["HTTP_REFERER"]
    assert add_expense(client, good) == 400
    assert add_expense(client, "") == 400
    assert add_expense(client, good, Referer="https://evil.example/") == 400


def test_a_form_survives_a_restart(tmp_path: Path) -> None:
    before = client_for(build(tmp_path))
    form_token = token(before)
    after = client_for(build(tmp_path))
    name, value = session_cookie(before).split("=", 1)
    after.set_cookie(name, value, domain=ADDRESS, secure=True)
    assert add_expense(after, form_token) == 302


def test_the_headers_fit_a_website(member: FlaskClient) -> None:
    headers = member.get("/", base_url=BASE).headers
    assert headers["Strict-Transport-Security"] == "max-age=31536000"
    assert headers["Referrer-Policy"] == "same-origin"
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    style = member.get("/static/css/base.css", base_url=BASE).headers
    assert style.get("Cache-Control") != "no-store"


# Problems


def failing(error: Exception) -> Callable[[], SqliteExpenseRepository]:
    def open_storage() -> SqliteExpenseRepository:
        raise error

    return open_storage


def test_an_unexpected_error_is_logged_without_its_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_hosted_app(
        SETTINGS,
        open_storage=failing(RuntimeError("Made-up lunch 12.50")),
        current_member=lambda: SAM,
    )
    with caplog.at_level(logging.ERROR):
        reply = client_for(app).get("/expenses", base_url=BASE)
    assert reply.status_code == 500
    assert "RuntimeError" in caplog.text
    assert "Made-up lunch" not in caplog.text
    assert b"Made-up lunch" not in reply.data


def test_without_storage_a_member_gets_a_clear_message() -> None:
    app = create_hosted_app(SETTINGS, current_member=lambda: SAM)
    reply = client_for(app).get("/expenses", base_url=BASE)
    assert reply.status_code == 503
    assert b"PennyTrack has no online storage yet." in reply.data
