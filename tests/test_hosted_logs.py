"""What the website's log holds, and what it never does (NFR-37, ADR 0049)."""

import logging
import re
from collections.abc import Callable, Iterator

import psycopg
import pytest
from fake_google import FakeGoogle
from flask import Flask
from flask.testing import FlaskClient
from test_limits import account_of
from test_member_pages_database import add, operator, people, send, site, token
from test_sign_in import BASE, create, get, new_browser, settings_for, sign_in
from test_sign_in_database import invite

from pennytrack.repository import StorageError
from pennytrack_hosted.__main__ import build_website
from pennytrack_hosted.logs import PrivateFormatter, write_logs
from pennytrack_hosted.postgres_repository import plain_errors

__all__ = ["operator", "people", "site"]

LINE = re.compile(r"INFO GET (\S+|\(no such page\)) \d{3} \d+ ms$")


@pytest.fixture
def lines(caplog: pytest.LogCaptureFixture) -> Iterator[Callable[[], list[str]]]:
    """Return what was logged since the last time, as the host would get it."""
    caplog.set_level(logging.INFO, logger="pennytrack")

    def read() -> list[str]:
        found = [PrivateFormatter().format(record) for record in caplog.records]
        caplog.clear()
        # Without the date and the time.
        return [line.split(" ", 2)[2] for line in found]

    yield read


def test_each_request_has_one_line(
    people: dict[str, FlaskClient],
    operator: psycopg.Connection,
    lines: Callable[[], list[str]],
) -> None:
    sam = people["sam"]
    lines()
    for path in (
        "/expenses?q=secret+words&category=Food",
        "/expenses/EXP-0001/edit",
        "/expenses/EXP-0777/edit",
        "/api/expenses/EXP-0001?note=secret",
        "/secret/words?email=sam@example.com",
    ):
        sam.get(path, headers={"X-Forwarded-For": "203.0.113.9"}, base_url=BASE)
    found = lines()
    assert [re.sub(r" \d+ ms$", "", line) for line in found] == [
        "INFO GET /expenses 200",
        "INFO GET /expenses/<expense_id>/edit 200",
        "INFO GET /expenses/<expense_id>/edit 404",
        "INFO GET /api/expenses/<expense_id> 200",
        "INFO GET (no such page) 404",
    ]
    assert all(LINE.search(line) for line in found)
    add(sam, "Secret lunch")
    text = "\n".join([*found, *lines()])
    assert "INFO POST /expenses/new 302" in text
    account = str(account_of(operator, "sam"))
    for private in ("ecret", "EXP-", "sam", "203.0.113.9", "127.0.0.1", account):
        assert private not in text


def test_signing_in_and_leaving_name_nobody(
    site: Flask,
    google: FakeGoogle,
    operator: psycopg.Connection,
    lines: Callable[[], list[str]],
) -> None:
    invite(operator, "sam@example.com")
    google.google_id, google.email = "77001", "sam@example.com"
    browser = new_browser(site)
    sign_in(browser, google)
    create(browser)
    text = "\n".join(lines())
    assert "GET /sign-in/callback 303" in text
    assert "POST /sign-in/new-account 303" in text
    send(browser, "/settings/delete-account", email="sam@example.com")
    text += "\n".join(lines())
    for private in ("@", "state=", "code=", "77001"):
        assert private not in text


def test_shared_files_and_signs_of_life_are_left_out(
    site: Flask, lines: Callable[[], list[str]]
) -> None:
    browser = new_browser(site)
    for path in ("/health/live", "/static/css/base.css", "/favicon.ico"):
        assert get(browser, path).status_code == 200
    assert lines() == []
    get(browser, "/")
    assert len(lines()) == 1


def test_a_made_up_method_is_not_repeated(
    site: Flask, lines: Callable[[], list[str]]
) -> None:
    new_browser(site).open("/expenses", method="SECRET", base_url=BASE)
    (line,) = lines()
    assert "(other)" in line and "SECRET" not in line


def test_a_refused_address_and_an_error_have_a_line_too(
    site: Flask, lines: Callable[[], list[str]]
) -> None:
    def page(words: str) -> str:
        raise RuntimeError(f"secret {words}")

    site.add_url_rule("/boom/<words>", "boom", page)
    browser = new_browser(site)
    browser.get("/", base_url="https://secret.example")
    (line,) = lines()
    assert "INFO GET / 400" in line
    # Without the check that somebody is signed in.
    site.before_request_funcs[None] = site.before_request_funcs[None][:2]
    get(browser, "/boom/hidden")
    problem, line = lines()
    assert "ERROR Unexpected error on GET /boom/<words>: RuntimeError" in problem
    assert "INFO GET /boom/<words> 500" in line
    assert "secret" not in problem and "hidden" not in problem + line


def test_the_time_covers_the_whole_request(
    site: Flask, monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    from pennytrack_hosted import logs

    clock = iter([10.0, 11.5])
    monkeypatch.setattr(logs.time, "monotonic", lambda: next(clock))
    site.before_request_funcs[None] = site.before_request_funcs[None][:1]
    site.after_request_funcs[None] = site.after_request_funcs[None][:1]
    with site.test_request_context("/"):
        site.preprocess_request()
        site.process_response(site.response_class("made-up"))
    (line,) = lines()
    assert line.endswith("200 1500 ms")


# A database that does not answer


def test_a_silent_database_is_in_the_log(
    hosted_database: str, lines: Callable[[], list[str]]
) -> None:
    sleeping = hosted_database.rpartition("@")[0] + "@127.0.0.1:1/nowhere"
    app, database = build_website(settings_for(sleeping))
    assert get(new_browser(app), "/").status_code == 200
    with pytest.raises(StorageError):
        database.answer()
    database.close()
    text = "\n".join(lines())
    assert "WARNING The database does not answer." in text
    assert "127.0.0.1" not in text and "nowhere" not in text


def test_a_full_pool_is_in_the_log(
    hosted_database: str,
    monkeypatch: pytest.MonkeyPatch,
    lines: Callable[[], list[str]],
) -> None:
    _, database = build_website(settings_for(hosted_database))

    def full() -> None:
        raise psycopg.OperationalError("secret words")

    monkeypatch.setattr(database._pool, "getconn", full)
    with pytest.raises(StorageError):
        database.answer()
    database.close()
    assert lines() == ["WARNING The database said no: OperationalError"]


def test_a_refused_query_is_in_the_log_without_its_words(
    lines: Callable[[], list[str]],
) -> None:
    with pytest.raises(StorageError), plain_errors():
        raise psycopg.errors.CheckViolation("secret words")
    assert lines() == ["WARNING The database said no: CheckViolation"]


def test_a_save_that_fails_is_in_the_log(
    people: dict[str, FlaskClient],
    monkeypatch: pytest.MonkeyPatch,
    lines: Callable[[], list[str]],
) -> None:
    form = {"csrf_token": token(people["sam"])}
    lines()
    real = psycopg.Connection.commit
    calls = []

    def commit(connection: psycopg.Connection) -> None:
        # The first one notes that the session was used.
        calls.append(1)
        if len(calls) > 1:
            raise psycopg.OperationalError("secret words")
        real(connection)

    with monkeypatch.context() as broken:
        broken.setattr(psycopg.Connection, "commit", commit)
        reply = people["sam"].post(
            "/categories", data=form | {"name": "X"}, base_url=BASE
        )
    assert reply.status_code == 503
    first, second = lines()
    assert first == "WARNING The database said no: OperationalError"
    assert "POST /categories 503" in second


# Other packages


def record(name: str, error: BaseException | None = None) -> logging.LogRecord:
    info = None if error is None else (type(error), error, None)
    return logging.LogRecord(
        name, logging.ERROR, "/opt/app/task.py", 7, "secret %s", ("words",), info
    )


def test_other_packages_keep_their_words_to_themselves() -> None:
    line = PrivateFormatter().format(record("waitress", ValueError("secret")))
    assert line.endswith("waitress at task.py:7, ValueError (its message is left out)")
    assert "secret" not in line and "/opt" not in line
    assert "secret" not in PrivateFormatter().format(record("pennytracker"))
    assert "secret words" in PrivateFormatter().format(record("pennytrack.database"))
    assert "secret words" in PrivateFormatter().format(record("waitress.queue"))


def test_the_server_s_log_goes_through_it() -> None:
    root, own = logging.getLogger(), logging.getLogger("pennytrack")
    before = list(root.handlers), root.level, own.level
    try:
        write_logs()
        (handler,) = set(root.handlers) - set(before[0])
        assert isinstance(handler.formatter, PrivateFormatter)
        assert (root.level, own.level) == (logging.WARNING, logging.INFO)
    finally:
        root.handlers[:] = before[0]
        root.setLevel(before[1])
        own.setLevel(before[2])
