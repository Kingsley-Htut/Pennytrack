"""Tests for the launch secret that keeps the app's server to its window.

ADR 0026: the Mac app starts the web app with a secret made at each launch.
Its window opens the start address once, gets a cookie that holds the
secret, and every other request without that cookie is refused. Other
programs on this Mac and web pages in a browser can reach the port but get
only a refusal. "pennytrack serve" runs without a secret, exactly as in 2.0.
"""

import http.client
import re
import threading
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from helpers import FakeServer, build_app, form_token, stored, text

from pennytrack.cli import main
from pennytrack.web import create_app
from pennytrack.web import server as web_server
from pennytrack.web.security import (
    LAUNCH_PATH_PREFIX,
    NOT_THIS_WINDOW_MESSAGE,
    NOT_THIS_WINDOW_TITLE,
    SECURITY_HEADERS,
    LaunchGate,
    launch_cookie_header,
    launch_cookie_name,
    launch_path,
    new_launch_secret,
)
from pennytrack.web.server import HOST, LocalServer, ServerNotReadyError

PORT = 51234
BASE = f"http://127.0.0.1:{PORT}"
COOKIE = f"pennytrack_launch_{PORT}"
SECRET = "s3cret-for-tests_" + "A" * 26
OTHER_SECRET = "0ther-secret-tests_" + "B" * 24
LUNCH = {
    "date": "2026-12-15",
    "amount": "12.50",
    "category": "Food",
    "description": "Lunch",
}
# Every kind of address the app answers, and one it does not.
EVERY_KIND_OF_ADDRESS = [
    "/",
    "/expenses",
    "/expenses/new",
    "/settings",
    "/api/health",
    "/api/expenses",
    "/api/csrf-token",
    "/api/export",
    "/static/css/base.css",
    "/static/js/app.js",
    "/favicon.ico",
    "/no-such-page",
]


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return build_app(tmp_path / "test.db", LAUNCH_SECRET=SECRET)


def window(app: Flask) -> FlaskClient:
    """A client that talks to the app on PORT, as the app's window does."""
    return app.test_client()


def get(client: FlaskClient, path: str, **kwargs: object):
    return client.get(path, base_url=BASE, **kwargs)


def launched(app: Flask) -> FlaskClient:
    """A window that has opened the start address, as the app does first."""
    client = window(app)
    response = get(client, launch_path(SECRET))
    assert response.status_code == 303, text(response)
    return client


def assert_refused(response, *, json: bool = False) -> None:
    assert response.status_code == 403
    if json:
        assert response.get_json() == {
            "error": {
                "status": 403,
                "title": NOT_THIS_WINDOW_TITLE,
                "message": NOT_THIS_WINDOW_MESSAGE,
            }
        }
    else:
        body = text(response)
        assert f"<h1>{NOT_THIS_WINDOW_TITLE}</h1>" in body
        assert NOT_THIS_WINDOW_MESSAGE in body


# --- Names and texts ---


def test_the_names_and_texts_are_the_agreed_ones() -> None:
    assert LAUNCH_PATH_PREFIX == "/launch/"
    assert launch_path("abc") == "/launch/abc"
    assert launch_cookie_name(PORT) == COOKIE
    assert launch_cookie_header(PORT, SECRET) == {"Cookie": f"{COOKIE}={SECRET}"}
    assert NOT_THIS_WINDOW_TITLE == "Not this window"
    assert NOT_THIS_WINDOW_MESSAGE == (
        "This PennyTrack only answers its own app window. Open PennyTrack from "
        "the Dock or the Applications folder."
    )


def test_each_launch_gets_a_new_long_secret_that_is_safe_in_an_address() -> None:
    secrets = {new_launch_secret() for _ in range(50)}
    assert len(secrets) == 50
    for secret in secrets:
        assert re.fullmatch(r"[A-Za-z0-9_-]{43,}", secret)


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "short",
        "A" * 31,
        "has space " + "A" * 30,
        "has/slash" + "A" * 30,
        "\u00e9" * 40,
        "A" * 40 + ";",
        b"A" * 40,
        12345,
    ],
)
def test_an_unusable_secret_is_refused_when_the_app_is_built(
    tmp_path: Path, secret: object
) -> None:
    with pytest.raises(ValueError, match="LAUNCH_SECRET"):
        create_app(tmp_path / "test.db", {"LAUNCH_SECRET": secret})
    assert not (tmp_path / "test.db").exists()


# --- Without the cookie, everything is refused ---


@pytest.mark.parametrize("path", EVERY_KIND_OF_ADDRESS)
def test_every_address_is_refused_without_the_cookie(app: Flask, path: str) -> None:
    response = get(window(app), path)
    assert_refused(response, json=path.startswith("/api/"))


def test_a_wrong_cookie_is_refused(app: Flask) -> None:
    client = window(app)
    for value in (OTHER_SECRET, SECRET[:-1], SECRET + "A", "", SECRET.lower()):
        client.set_cookie(COOKIE, value, domain="127.0.0.1")
        assert_refused(get(client, "/"))


def test_the_cookie_of_another_port_is_refused(app: Flask) -> None:
    client = window(app)
    client.set_cookie(launch_cookie_name(PORT + 1), SECRET, domain="127.0.0.1")
    assert_refused(get(client, "/"))


def test_a_refused_change_never_reaches_the_csrf_check_or_the_database(
    app: Flask, tmp_path: Path
) -> None:
    client = window(app)
    form = client.post("/expenses/new", base_url=BASE, data=LUNCH)
    api = client.post("/api/expenses", base_url=BASE, json=LUNCH)
    assert_refused(form)
    assert_refused(api, json=True)
    assert not (tmp_path / "test.db").exists()


def test_the_host_check_still_comes_first(app: Flask) -> None:
    client = launched(app)
    response = client.get("/", base_url=BASE, headers={"Host": f"evil.example:{PORT}"})
    assert response.status_code == 400
    assert "<h1>Wrong address</h1>" in text(response)


@pytest.mark.parametrize("path", ["/", "/api/health", "/static/css/base.css"])
def test_refusals_carry_the_security_headers(app: Flask, path: str) -> None:
    response = get(window(app), path)
    assert response.status_code == 403
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


# --- The start address ---


def test_the_start_address_sets_the_cookie_and_goes_to_the_dashboard(
    app: Flask,
) -> None:
    response = get(window(app), launch_path(SECRET))
    assert response.status_code == 303
    assert response.headers["Location"] == "/"
    assert response.headers["Cache-Control"] == "no-store"
    cookie = response.headers["Set-Cookie"]
    parts = [part.strip() for part in cookie.split(";")]
    assert parts[0] == f"{COOKIE}={SECRET}"
    assert "HttpOnly" in parts
    assert "SameSite=Strict" in parts
    assert "Path=/" in parts
    # No expiry: the cookie ends when the app quits.
    assert not any(part.lower().startswith(("expires", "max-age")) for part in parts)
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


def test_the_start_address_works_only_once(app: Flask) -> None:
    launched(app)
    assert_refused(get(window(app), launch_path(SECRET)))


def test_the_window_can_open_the_start_address_again(app: Flask) -> None:
    client = launched(app)
    response = get(client, launch_path(SECRET))
    assert response.status_code == 303
    assert response.headers["Location"] == "/"


@pytest.mark.parametrize(
    "path",
    [
        launch_path(OTHER_SECRET),
        launch_path(SECRET[:-1]),
        launch_path(SECRET + "A"),
        launch_path(SECRET.upper()),
        launch_path(SECRET) + "/",
        launch_path(SECRET) + "/more",
        LAUNCH_PATH_PREFIX,
        "/launch",
        "/launch/\u00e9\u00e9",
    ],
)
def test_a_wrong_start_address_is_refused_and_does_not_use_up_the_secret(
    app: Flask, path: str
) -> None:
    assert_refused(get(window(app), path))
    launched(app)


def test_the_start_address_only_answers_get(app: Flask) -> None:
    client = window(app)
    assert_refused(client.post(launch_path(SECRET), base_url=BASE))
    launched(app)


def test_the_secret_is_not_shown_in_any_page(app: Flask) -> None:
    client = launched(app)
    for path in ("/", "/settings", "/no-such-page"):
        assert SECRET not in text(get(client, path))
    assert SECRET not in text(get(window(app), launch_path(SECRET)))


# --- The window's own requests work ---


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/expenses",
        "/settings",
        "/api/expenses",
        "/api/export",
        "/static/css/base.css",
        "/static/js/app.js",
        "/favicon.ico",
    ],
)
def test_the_window_can_open_every_kind_of_address(app: Flask, path: str) -> None:
    assert get(launched(app), path).status_code == 200


def test_the_window_gets_health_and_downloads(app: Flask) -> None:
    client = launched(app)
    assert get(client, "/api/health").get_json() == {"status": "ok"}
    export = get(client, "/api/export")
    assert "attachment" in export.headers["Content-Disposition"]


def test_the_window_can_save_forms_and_use_the_api(app: Flask, tmp_path: Path) -> None:
    client = launched(app)
    page = get(client, "/expenses/new")
    saved = client.post(
        "/expenses/new",
        base_url=BASE,
        data={**LUNCH, "csrf_token": form_token(text(page))},
    )
    token = get(client, "/api/csrf-token").get_json()["csrf_token"]
    api = client.post(
        "/api/expenses",
        base_url=BASE,
        json={**LUNCH, "description": "Dinner"},
        headers={"X-CSRFToken": token},
    )
    assert saved.status_code == 302
    assert api.status_code == 201
    assert [row[4] for row in stored(tmp_path / "test.db")] == ["Lunch", "Dinner"]


def test_csrf_protection_stays_on_for_the_window(app: Flask, tmp_path: Path) -> None:
    client = launched(app)
    response = client.post("/expenses/new", base_url=BASE, data=LUNCH)
    assert response.status_code == 400
    assert "<h1>Form expired</h1>" in text(response)
    assert not (tmp_path / "test.db").exists()


# --- The gate itself ---


def test_the_gate_lets_only_one_of_many_racing_windows_in() -> None:
    gate = LaunchGate(SECRET)
    results: list[bool] = []
    barrier = threading.Barrier(20)

    def try_once() -> None:
        barrier.wait()
        results.append(gate.redeem(SECRET))

    threads = [threading.Thread(target=try_once) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == 1


def test_the_gate_checks_cookies_and_start_codes() -> None:
    gate = LaunchGate(SECRET)
    assert gate.accepts(SECRET)
    assert not gate.accepts(None)
    assert not gate.accepts(OTHER_SECRET)
    assert not gate.accepts("\u00e9")
    assert not gate.redeem(OTHER_SECRET)
    assert not gate.redeem("\u00e9")
    assert gate.redeem(SECRET)
    assert not gate.redeem(SECRET)
    # Using the start address does not change what the cookie must hold.
    assert gate.accepts(SECRET)


# --- Browser mode stays as in 2.0 ---


def test_without_a_secret_pages_open_as_in_2_0(tmp_path: Path) -> None:
    client = build_app(tmp_path / "test.db").test_client()
    for path in ("/", "/api/health", "/static/css/base.css", "/favicon.ico"):
        assert get(client, path).status_code == 200


def test_without_a_secret_there_is_no_start_address(tmp_path: Path) -> None:
    client = build_app(tmp_path / "test.db").test_client()
    response = get(client, launch_path(SECRET))
    assert response.status_code == 404
    assert "Set-Cookie" not in response.headers


def test_pennytrack_serve_runs_without_a_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    servers: list[FakeServer] = []

    def fake_open(app: Flask, port: int) -> FakeServer:
        servers.append(FakeServer(app, port))
        return servers[-1]

    monkeypatch.setattr(web_server, "open_server", fake_open)
    assert main(["serve", "--db-file", str(tmp_path / "serve.db")]) == 0
    app = servers[0].app
    assert app.config.get("LAUNCH_SECRET") is None
    assert app.test_client().get("/").status_code == 200


# --- A real server on a free port ---


def raw_get(port: int, path: str, headers: dict[str, str] | None = None):
    connection = http.client.HTTPConnection(HOST, port, timeout=5)
    try:
        connection.request("GET", path, headers=headers or {})
        reply = connection.getresponse()
        return reply.status, dict(reply.getheaders()), reply.read()
    finally:
        connection.close()


def test_a_real_server_refuses_other_programs_and_serves_the_window(
    tmp_path: Path,
) -> None:
    secret = new_launch_secret()
    app = create_app(tmp_path / "real.db", {"LAUNCH_SECRET": secret})
    with LocalServer.open(app, 0) as server:
        server.start()
        with pytest.raises(ServerNotReadyError):
            server.wait_until_ready(timeout=0.5)
        server.wait_until_ready(headers=launch_cookie_header(server.port, secret))

        status, _, body = raw_get(server.port, "/api/health")
        assert status == 403
        assert NOT_THIS_WINDOW_TITLE.encode() in body

        status, headers, _ = raw_get(server.port, launch_path(secret))
        assert status == 303
        name = launch_cookie_name(server.port)
        assert headers["Set-Cookie"].startswith(f"{name}={secret};")

        status, _, _ = raw_get(
            server.port, "/", headers=launch_cookie_header(server.port, secret)
        )
        assert status == 200
        status, _, _ = raw_get(server.port, launch_path(secret))
        assert status == 403
