"""The two health checks, and the operator's command for them (ADR 0049)."""

import importlib.util
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import ModuleType

import psycopg
import pytest
from flask import Flask
from made_up_google import HEALTH_KEY
from postgres import as_operator, signed_in_as
from test_sign_in import get, new_browser, settings_for

from pennytrack_hosted import account_deletion, request_database
from pennytrack_hosted.__main__ import build_website
from pennytrack_hosted.app import create_hosted_app

PATH = "/health/database"
RIGHT = {"Authorization": f"Bearer {HEALTH_KEY}"}


def load_command() -> ModuleType:
    """Return scripts/check_website.py, which is not a package."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "check_website.py"
    spec = importlib.util.spec_from_file_location("check_website", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMAND = load_command()


def ask(app: Flask, headers: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    return new_browser(app).get(
        PATH, headers=headers, base_url="https://pennytrack.example"
    )


@pytest.fixture
def site(hosted_database: str, deleted_list: str) -> Iterator[Flask]:
    app, database = build_website(settings_for(hosted_database, deleted_list))
    yield app
    database.close()


# The address


def test_both_databases_are_asked(site: Flask) -> None:
    reply = ask(site, RIGHT)
    assert reply.status_code == 200
    answer = reply.get_json()
    assert answer["status"] == "ok"
    assert answer["milliseconds"].keys() == {"database", "deleted_list"}
    assert all(0 <= time < 10_000 for time in answer["milliseconds"].values())
    assert reply.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "given",
    [
        None,
        "",
        "Bearer",
        "Bearer ",
        HEALTH_KEY,
        f"Basic {HEALTH_KEY}",
        f"Bearer {HEALTH_KEY}x",
        f"Bearer {HEALTH_KEY[:-1]}",
        "Bearer \u00e9",
    ],
)
def test_without_the_key_there_is_no_such_page(
    monkeypatch: pytest.MonkeyPatch, given: str | None
) -> None:
    """And no database is asked, so nobody can keep it awake."""

    def connect(*arguments: object, **options: object) -> None:
        raise AssertionError("A database was asked.")

    app, database = build_website(settings_for("postgresql://db.example/pennytrack"))
    monkeypatch.setattr(database, "answer", connect)
    monkeypatch.setattr(request_database.RequestDatabase, "_borrow", connect)
    monkeypatch.setattr(account_deletion.psycopg, "connect", connect)
    reply = ask(app, None if given is None else {"Authorization": given})
    assert reply.status_code == 404
    assert reply.data == get(new_browser(app), "/no-such-page").data


@pytest.mark.parametrize("broken", ["database", "deleted_list"])
def test_a_database_that_cannot_be_used_is_named(
    hosted_database: str,
    deleted_list: str,
    caplog: pytest.LogCaptureFixture,
    broken: str,
) -> None:
    wrong = {"database": hosted_database, "deleted_list": deleted_list}
    wrong[broken] = signed_in_as(wrong[broken], "nobody", "made-up-wrong-words")
    app, database = build_website(settings_for(*wrong.values()))
    reply = ask(app, RIGHT)
    database.close()
    assert reply.status_code == 503
    answer = reply.get_json()
    assert answer["status"] == "unavailable"
    missing = [name for name, time in answer["milliseconds"].items() if time is None]
    assert missing == [broken]
    assert f"The health check failed: {broken} (" in caplog.text
    kind = {
        "database": "The database does not answer.",
        "deleted_list": "the list said no (OperationalError)",
    }
    assert kind[broken] in caplog.text
    for private in ("made-up-wrong-words", "127.0.0.1", HEALTH_KEY):
        assert private not in caplog.text + reply.text


def test_asking_leaves_nothing_on_the_list(site: Flask, deleted_list: str) -> None:
    ask(site, RIGHT)
    with psycopg.connect(as_operator(deleted_list)) as connection:
        row = connection.execute(
            "SELECT count(*) FROM pennytrack.deleted_accounts"
        ).fetchone()
    assert row == (0,)


def test_a_website_without_databases_is_not_well() -> None:
    app = create_hosted_app(settings_for("postgresql://db.example/pennytrack"))
    assert ask(app, RIGHT).status_code == 503


def test_the_sign_of_life_asks_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    def connect(*arguments: object, **options: object) -> None:
        raise AssertionError("A database was asked.")

    monkeypatch.setattr(request_database.RequestDatabase, "_borrow", connect)
    app, _ = build_website(settings_for("postgresql://db.example/pennytrack"))
    assert get(new_browser(app), "/health/live").get_json() == {"status": "ok"}


# The operator's command

Answers = dict[str, tuple[int, object]]
GOOD: Answers = {
    "/health/live": (200, {"status": "ok"}),
    PATH: (200, {"status": "ok", "milliseconds": {"database": 7, "deleted_list": 9}}),
}


@pytest.fixture
def serve() -> Iterator[Callable[[Answers], str]]:
    """Return a way to start a made-up website. It remembers the keys it was sent."""
    servers: list[HTTPServer] = []

    def start(answers: Answers) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                asked.append((self.path, self.headers.get("Authorization")))
                status, body = answers.get(self.path, (404, None))
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", str(body))
                self.end_headers()
                if status != 302:
                    self.wfile.write(json.dumps(body).encode())

            def log_message(self, *arguments: object) -> None:
                """Say nothing."""

        server = HTTPServer(("localhost", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://localhost:{server.server_port}"

    asked: list[tuple[str, str | None]] = []
    start.asked = asked  # type: ignore[attr-defined]
    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1")


def run(address: str) -> int:
    given = {COMMAND.ADDRESS_SETTING: address, COMMAND.KEY_SETTING: HEALTH_KEY}
    return COMMAND.main(given)


def test_the_command_shows_the_times(
    serve: Callable[[Answers], str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(serve(GOOD)) == 0
    printed = capsys.readouterr().out
    assert "the main database answers: 7 ms" in printed
    assert "the list of deleted accounts answers: 9 ms" in printed
    assert "DONE: everything answers." in printed
    assert HEALTH_KEY not in printed
    # The first question needs no key, so it is sent none.
    assert serve.asked == [  # type: ignore[attr-defined]
        ("/health/live", None),
        (PATH, f"Bearer {HEALTH_KEY}"),
    ]


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"/health/live": (500, None)}, "The website answered 500."),
        ({PATH: (404, None)}, "does not know this key"),
        ({PATH: (502, "made-up words")}, "The database check answered 502."),
        ({PATH: (302, "/health/live")}, "The database check answered 302."),
        (
            {PATH: (503, {"milliseconds": {"database": None, "deleted_list": 9}})},
            "Something is wrong.",
        ),
    ],
)
def test_the_command_says_what_is_wrong(
    serve: Callable[[Answers], str],
    capsys: pytest.CaptureFixture[str],
    answers: Answers,
    message: str,
) -> None:
    assert run(serve({**GOOD, **answers})) == 1
    printed = capsys.readouterr()
    assert message in printed.err
    assert "DONE" not in printed.out


def test_the_key_never_follows_to_another_address(
    serve: Callable[[Answers], str],
) -> None:
    other = serve(GOOD)
    here = serve({**GOOD, PATH: (302, f"{other}{PATH}")})
    assert run(here) == 1
    assert len(serve.asked) == 2  # type: ignore[attr-defined]


def test_no_answer_is_no_crash(capsys: pytest.CaptureFixture[str]) -> None:
    assert run("http://localhost:1") == 1
    assert "No answer" in capsys.readouterr().err


@pytest.mark.parametrize(
    "address",
    [
        "http://pennytrack.example",
        "pennytrack.example",
        "ftp://localhost",
        "https://",
        "https://pennytrack.example/expenses",
        "https://somebody@pennytrack.example",
        "http://localhost.evil.example",
    ],
)
def test_an_address_that_would_show_the_key_is_refused(
    address: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*arguments: object) -> None:
        raise AssertionError("It was asked.")

    monkeypatch.setattr(COMMAND, "ask", refuse)
    assert run(address) == 1
    assert "STOP: " in capsys.readouterr().err
