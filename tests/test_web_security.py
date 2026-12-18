"""Tests for the protection against other websites (ADR 0021, ADR 0022)."""

from collections.abc import Iterable
from pathlib import Path
from wsgiref.types import StartResponse, WSGIEnvironment

import pytest
from flask import Flask
from helpers import build_app, form_token, stored, text
from werkzeug.test import Client

from pennytrack.web.security import (
    CONTENT_SECURITY_POLICY,
    SECURITY_HEADERS,
    WRONG_ADDRESS_MESSAGE,
    is_allowed_host,
    session_cookie_name,
)

ALLOWED_HOSTS = [
    "127.0.0.1:8765",
    "localhost:8766",
    "127.0.0.1",
    "localhost",
    "LocalHost:8765",
    "127.0.0.1:65535",
]
# What a page from another website sends after DNS rebinding, and look-alikes.
REFUSED_HOSTS = [
    "evil.example",
    "evil.example:8765",
    "127.0.0.1.evil.example:8765",
    "localhost.evil.example:8765",
    "evil.example.localhost:8765",
    "127.0.0.2:8765",
    "0.0.0.0:8765",
    "[::1]:8765",
    "localhost.:8765",
    "127.0.0.1:8765@evil.example",
    "127.0.0.1:8765 evil.example",
    "127.0.0.1:",
    "127.0.0.1:123456",
    "localhost:abc",
    "\uff4cocalhost:8765",
    "localho\u017ft:8765",
    "",
]
LUNCH = {
    "date": "2026-12-15",
    "amount": "12.50",
    "category": "Food",
    "description": "Lunch",
}


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return build_app(tmp_path / "test.db")


def refused_page(app: Flask, path: str, host: str) -> str:
    """Return the body of a GET that must be refused as sent to another name."""
    response = app.test_client().get(path, headers={"Host": host})
    assert response.status_code == 400
    return text(response)


# --- Which names are this computer ---


@pytest.mark.parametrize("host", ALLOWED_HOSTS)
def test_127_0_0_1_and_localhost_are_allowed_with_any_port(host: str) -> None:
    assert is_allowed_host(host)


@pytest.mark.parametrize("host", [*REFUSED_HOSTS, None])
def test_every_other_name_is_refused(host: str | None) -> None:
    assert not is_allowed_host(host)


@pytest.mark.parametrize("host", ALLOWED_HOSTS)
def test_pages_open_when_sent_to_this_computer(app: Flask, host: str) -> None:
    response = app.test_client().get("/expenses", headers={"Host": host})
    assert response.status_code == 200


# --- Requests sent to another name ---


@pytest.mark.parametrize("host", REFUSED_HOSTS)
def test_a_page_sent_to_another_name_is_refused(app: Flask, host: str) -> None:
    body = refused_page(app, "/expenses", host)
    assert "<h1>Wrong address</h1>" in body
    assert WRONG_ADDRESS_MESSAGE in body


def test_the_api_refuses_another_name_in_json(app: Flask) -> None:
    response = app.test_client().get(
        "/api/expenses", headers={"Host": "evil.example:8765"}
    )
    assert response.status_code == 400
    assert response.get_json() == {
        "error": {
            "status": 400,
            "title": "Wrong address",
            "message": WRONG_ADDRESS_MESSAGE,
        }
    }


@pytest.mark.parametrize(
    "path", ["/", "/api/health", "/static/css/base.css", "/no-such-page"]
)
def test_every_kind_of_address_is_covered(app: Flask, path: str) -> None:
    assert "Wrong address" in refused_page(app, path, "evil.example:8765")


def test_a_refused_request_never_opens_the_database(app: Flask, tmp_path: Path) -> None:
    refused_page(app, "/expenses", "evil.example:8765")
    refused_page(app, "/api/health", "evil.example:8765")
    assert not (tmp_path / "test.db").exists()


def test_the_host_check_comes_before_the_csrf_check(app: Flask, tmp_path: Path) -> None:
    client = app.test_client()
    form = client.post(
        "/expenses/new", data=LUNCH, headers={"Host": "evil.example:8765"}
    )
    api = client.post("/api/expenses", json=LUNCH, headers={"Host": "evil.example"})
    assert form.status_code == api.status_code == 400
    assert "<h1>Wrong address</h1>" in text(form)
    assert api.get_json()["error"]["title"] == "Wrong address"
    assert not (tmp_path / "test.db").exists()


def test_a_rebinding_attack_gets_no_token_and_changes_nothing(
    app: Flask, tmp_path: Path
) -> None:
    # What a script on evil.example can try once its name points at PennyTrack.
    client = app.test_client()
    rebound = {"Host": "evil.example:8765"}
    reply = client.get("/api/csrf-token", headers=rebound)
    token = (reply.get_json() or {}).get("csrf_token", "")
    client.post("/api/expenses", json=LUNCH, headers={**rebound, "X-CSRFToken": token})
    assert reply.status_code == 400
    assert token == ""
    assert not (tmp_path / "test.db").exists()


# --- Two servers in one browser ---


def browser_for(apps: dict[str, Flask]) -> Client:
    """Return one browser for several servers, each found by its port.

    Like a real browser, the client keeps one set of cookies for 127.0.0.1,
    whatever the port, so every server is sent every server's cookies.
    """

    def by_port(
        environ: WSGIEnvironment, start_response: StartResponse
    ) -> Iterable[bytes]:
        return apps[environ["SERVER_PORT"]](environ, start_response)

    return Client(by_port)


def test_each_port_has_its_own_cookie_name() -> None:
    assert session_cookie_name(8765) == "pennytrack_8765"
    assert session_cookie_name(8766) == "pennytrack_8766"


def test_two_servers_side_by_side_keep_their_forms_working(
    tmp_path: Path,
) -> None:
    apps = {
        str(port): build_app(
            tmp_path / f"{port}.db", SESSION_COOKIE_NAME=session_cookie_name(port)
        )
        for port in (8765, 8766)
    }
    browser = browser_for(apps)
    first, second = "http://127.0.0.1:8765", "http://127.0.0.1:8766"

    form = browser.get("/expenses/new", base_url=first)
    # The other app's form, opened in another tab before the first is sent.
    browser.get("/expenses/new", base_url=second)
    response = browser.post(
        "/expenses/new",
        base_url=first,
        data={**LUNCH, "csrf_token": form_token(text(form))},
    )

    assert response.status_code == 302
    assert stored(tmp_path / "8765.db") == [
        ("EXP-0001", "2026-12-15", "12.50", "Food", "Lunch")
    ]
    for name in ("pennytrack_8765", "pennytrack_8766"):
        assert browser.get_cookie(name, domain="127.0.0.1") is not None


# --- Security headers on every response ---


def header_app(tmp_path: Path) -> Flask:
    """The app, with one extra address that fails the way a bug would."""
    app = build_app(tmp_path / "test.db", PROPAGATE_EXCEPTIONS=False)

    def broken() -> str:
        raise RuntimeError("a bug")

    app.add_url_rule("/broken", "broken", broken)
    return app


@pytest.mark.parametrize(
    ("method", "path", "host", "status"),
    [
        ("get", "/", "localhost", 200),
        ("get", "/expenses/new", "localhost", 200),
        ("get", "/api/health", "localhost", 200),
        ("get", "/api/export", "localhost", 200),
        ("get", "/static/css/base.css", "localhost", 200),
        ("get", "/static/js/app.js", "localhost", 200),
        ("get", "/favicon.ico", "localhost", 200),
        ("post", "/expenses/new", "localhost", 400),
        ("get", "/expenses", "evil.example:8765", 400),
        ("get", "/no-such-page", "localhost", 404),
        ("post", "/", "localhost", 405),
        ("get", "/broken", "localhost", 500),
    ],
)
def test_every_kind_of_response_carries_the_security_headers(
    tmp_path: Path, method: str, path: str, host: str, status: int
) -> None:
    client = header_app(tmp_path).test_client()
    response = getattr(client, method)(path, headers={"Host": host})
    assert response.status_code == status
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


def test_the_content_security_policy_allows_only_pennytrack_itself() -> None:
    assert CONTENT_SECURITY_POLICY == (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; form-action 'self'; frame-ancestors 'none'; "
        "base-uri 'none'"
    )


def test_the_other_headers_have_their_strict_values() -> None:
    assert SECURITY_HEADERS == {
        "Content-Security-Policy": CONTENT_SECURITY_POLICY,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }
