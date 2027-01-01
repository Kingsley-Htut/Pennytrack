"""The hosted edition's server: clean stops, HTTPS and starting problems.

These run a real server, because the first problem and the second one below
do not show in Flask's test client (docs/migration-log.md, M8 and M9).
"""

import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

import pytest
from flask import Flask, request
from made_up_google import CLIENT_ID, CLIENT_SECRET, GOOGLE_ENVIRONMENT, LIST_URL
from made_up_google import HEALTH_KEY as KEY

from pennytrack.web.server import LocalServer
from pennytrack_hosted.__main__ import main, open_hosted_server, stop_like_ctrl_c
from pennytrack_hosted.app import LIVE_PATH, create_hosted_app
from pennytrack_hosted.sessions import Member
from pennytrack_hosted.settings import (
    ADDRESS,
    DATABASE_URL,
    DELETED_LIST_URL,
    HEALTH_KEY,
    PORT,
    SECRET_KEY,
    HostedSettings,
)

HOST = "pennytrack.example"
SECRET = "0123456789abcdefghijklmnopqrstuv"
DATABASE = "postgresql://app:made-up-password@db.example/pennytrack"

pytestmark = pytest.mark.skipif(
    not os.name == "posix", reason="sends SIGTERM, which needs macOS or Linux"
)


def fetch(port: int, path: str, headers: Mapping[str, str] | None = None) -> str:
    """Return the body of a page of the server on ``port``."""
    url = f"http://127.0.0.1:{port}{path}"
    asked = urllib.request.Request(url, headers={"Host": HOST, **(headers or {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(asked, timeout=15) as reply:
        return reply.read().decode("utf-8")


@contextmanager
def running(app: Flask) -> Iterator[int]:
    """Serve ``app`` as the container does, on a free port."""
    with LocalServer(open_hosted_server(app, 0)) as server:
        server.start()
        yield server.port


SAM = Member(uuid.uuid4(), "sam@example.com")


def open_app() -> Flask:
    """The website for someone who is signed in, with two extra pages."""
    settings = HostedSettings(
        HOST, SECRET, DATABASE, CLIENT_ID, CLIENT_SECRET, LIST_URL, KEY
    )
    app = create_hosted_app(settings, current_member=lambda: SAM)
    app.add_url_rule("/test/scheme", "scheme", lambda: request.scheme)
    return app


def test_the_app_learns_that_a_visitor_used_https() -> None:
    with running(open_app()) as port:
        assert fetch(port, "/test/scheme") == "http"
        assert fetch(port, "/test/scheme", {"X-Forwarded-Proto": "https"}) == "https"


def test_the_server_does_not_name_its_software() -> None:
    with running(open_app()) as port:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}{LIVE_PATH}", timeout=15) as reply:
            assert "waitress" not in str(reply.headers).lower()


def test_a_request_that_is_running_is_finished_before_a_stop() -> None:
    app = open_app()
    started = threading.Event()

    def slow() -> str:
        started.set()
        time.sleep(1.0)
        return "finished"

    app.add_url_rule("/test/slow", "slow", slow)
    server = LocalServer(open_hosted_server(app, 0))
    answers: list[str] = []
    visitor = threading.Thread(
        target=lambda: answers.append(fetch(server.port, "/test/slow"))
    )

    def host_stops_it() -> None:
        started.wait(10)
        os.kill(os.getpid(), signal.SIGTERM)

    previous = signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    try:
        visitor.start()
        threading.Thread(target=host_stops_it, daemon=True).start()
        server.serve_until_stopped()
    finally:
        signal.signal(signal.SIGTERM, previous)
    visitor.join(10)
    assert answers == ["finished"]


def free_port() -> int:
    """Return a port that is free now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_the_command_serves_until_the_host_stops_it() -> None:
    port = free_port()
    settings = {
        ADDRESS: HOST,
        SECRET_KEY: SECRET,
        DATABASE_URL: DATABASE,
        PORT: str(port),
        DELETED_LIST_URL: LIST_URL,
        HEALTH_KEY: KEY,
        **GOOGLE_ENVIRONMENT,
    }
    with subprocess.Popen(
        [sys.executable, "-m", "pennytrack_hosted"],
        env={**os.environ, **settings},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    assert "ok" in fetch(port, LIVE_PATH)
                    break
                except OSError:
                    assert time.monotonic() < deadline, "The website did not start."
                    time.sleep(0.1)
            with pytest.raises(urllib.error.HTTPError, match="401"):
                fetch(port, "/expenses")
            check = [sys.executable, "-m", "pennytrack_hosted.healthcheck"]
            environment = {**os.environ, PORT: str(port), "no_proxy": "127.0.0.1"}
            assert subprocess.run(check, env=environment, check=False).returncode == 0
            process.send_signal(signal.SIGTERM)
            output, _ = process.communicate(timeout=20)
        finally:
            process.kill()
    assert process.returncode == 0
    # The made-up database does not exist, and that is no reason not to start.
    assert without_times(output) == [
        "The database does not answer. PennyTrack starts without it for now.",
        "PennyTrack is ready.",
        "INFO GET /expenses 401",
        "PennyTrack has stopped.",
    ]


def without_times(output: str) -> list[str]:
    """Return what the real command wrote, without when and how long."""
    lines = [re.sub(r"^[-0-9]{10} [0-9:,]{12} ", "", x) for x in output.splitlines()]
    return [re.sub(r" \d+ ms$", "", line) for line in lines]


def start_and_stop(database: str) -> tuple[int, str, list[int]]:
    """Run the command until it is ready. Return how it ended and what it said.

    The last part is what a visitor who is not signed in is told.
    """
    port = free_port()
    settings = {
        ADDRESS: HOST,
        SECRET_KEY: SECRET,
        DATABASE_URL: database,
        PORT: str(port),
        DELETED_LIST_URL: LIST_URL,
        HEALTH_KEY: KEY,
        **GOOGLE_ENVIRONMENT,
    }
    answers: list[int] = []
    with subprocess.Popen(
        [sys.executable, "-m", "pennytrack_hosted"],
        env={**os.environ, **settings},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        try:
            deadline = time.monotonic() + 20
            while process.poll() is None and not answers:
                assert time.monotonic() < deadline, "The website did not start."
                try:
                    fetch(port, LIVE_PATH)
                except OSError:
                    time.sleep(0.1)
                    continue
                for path in ("/expenses", "/budgets", "/categories", "/api/settings"):
                    with pytest.raises(urllib.error.HTTPError) as refused:
                        fetch(port, path)
                    answers.append(refused.value.code)
                process.send_signal(signal.SIGTERM)
            output, _ = process.communicate(timeout=20)
        finally:
            process.kill()
    return process.returncode, output, answers


def test_the_command_starts_with_its_real_database(hosted_database: str) -> None:
    code, output, answers = start_and_stop(hosted_database)
    assert code == 0
    assert without_times(output) == [
        "PennyTrack is ready.",
        "INFO GET /expenses 401",
        "INFO GET /budgets 401",
        "INFO GET /categories 401",
        "INFO GET /api/settings 401",
        "PennyTrack has stopped.",
    ]
    # Being connected to a database opens nothing.
    assert answers == [401, 401, 401, 401]


def test_the_health_check_fails_when_nothing_answers() -> None:
    check = [sys.executable, "-m", "pennytrack_hosted.healthcheck"]
    environment = {**os.environ, PORT: str(free_port()), "no_proxy": "127.0.0.1"}
    assert subprocess.run(check, env=environment, check=False).returncode == 1


def test_the_command_does_not_start_without_settings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main({SECRET_KEY: "too-short-secret"}) == 1
    message = capsys.readouterr().err
    assert f"{ADDRESS} is missing" in message
    assert "too-short-secret" not in message
