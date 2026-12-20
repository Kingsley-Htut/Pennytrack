"""Ctrl+C stops ``pennytrack serve`` the way the app stops its server (Step 21).

Ctrl+C used to raise KeyboardInterrupt wherever the main thread was inside
Waitress. That could cut off a request that was still running, and, if it
landed while Waitress held one of its locks, leave the server hanging instead
of stopping: the likely cause of two tests that once timed out on a busy Mac.
Now Ctrl+C only asks the server to stop, and ``LocalServer.stop()`` lets
running requests send their answers first.

These send a real SIGINT to the test process itself, so they run on macOS
and Linux only.
"""

import os
import signal
import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from flask import Flask

from pennytrack.web import create_app
from pennytrack.web.server import HOST, LocalServer

pytestmark = pytest.mark.skipif(
    not os.name == "posix", reason="sends SIGINT, which needs macOS or Linux"
)


def slow_app(tmp_path: Path, started: threading.Event) -> Flask:
    """The web app with one extra page that takes a moment to answer."""
    app = create_app(tmp_path / "web.db", {"TESTING": True})

    def slow() -> str:
        started.set()
        threading.Event().wait(1.0)
        return "finished"

    app.add_url_rule("/test/slow", endpoint="slow", view_func=slow)
    app.add_url_rule("/test/ping", endpoint="ping", view_func=lambda: "pong")
    return app


def fetch(url: str, into: dict[str, object]) -> None:
    """Open ``url`` and keep its status and body, or the error."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=15) as reply:
            into["status"] = reply.status
            into["body"] = reply.read().decode("utf-8")
    except (OSError, urllib.error.URLError) as error:
        into["error"] = repr(error)


def press_ctrl_c_when(ready: threading.Event, times: int = 1) -> threading.Thread:
    """Send SIGINT to this process once ``ready`` is set, as Ctrl+C does.

    With ``times`` above 1 it presses again every 0.2 seconds, as an
    impatient person might.
    """

    def wait_and_press() -> None:
        if ready.wait(10):
            for press in range(times):
                if press:
                    threading.Event().wait(0.2)
                os.kill(os.getpid(), signal.SIGINT)

    presser = threading.Thread(target=wait_and_press, daemon=True)
    presser.start()
    return presser


def answered(server: LocalServer) -> threading.Event:
    """Return an event set once the server has answered a request.

    Only then is Ctrl+C sent, because before the server runs the test
    process's own Ctrl+C handling is still in place.
    """
    done = threading.Event()
    result: dict[str, object] = {}

    def ask() -> None:
        fetch(f"http://{HOST}:{server.port}/test/ping", result)
        if result.get("body") == "pong":
            done.set()

    threading.Thread(target=ask, daemon=True).start()
    return done


def accepts_connections(port: int) -> bool:
    """True if something is listening on 127.0.0.1 at ``port``."""
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


def test_ctrl_c_lets_a_running_request_send_its_answer(tmp_path: Path) -> None:
    started = threading.Event()
    server = LocalServer.open(slow_app(tmp_path, started), 0)
    result: dict[str, object] = {}
    client = threading.Thread(
        target=fetch, args=(f"http://{HOST}:{server.port}/test/slow", result)
    )
    client.start()
    press_ctrl_c_when(started)

    server.serve_until_stopped()

    client.join(15)
    assert result == {"status": 200, "body": "finished"}
    assert not accepts_connections(server.port)


def test_pressing_ctrl_c_twice_still_stops_cleanly(tmp_path: Path) -> None:
    started = threading.Event()
    server = LocalServer.open(slow_app(tmp_path, started), 0)
    result: dict[str, object] = {}
    client = threading.Thread(
        target=fetch, args=(f"http://{HOST}:{server.port}/test/slow", result)
    )
    client.start()
    press_ctrl_c_when(started, times=2)

    try:
        server.serve_until_stopped()
    except KeyboardInterrupt:
        pytest.fail("the second Ctrl+C broke out of the server's shutdown")

    client.join(15)
    assert result == {"status": 200, "body": "finished"}
    assert not accepts_connections(server.port)


def test_ctrl_c_while_idle_stops_and_frees_the_port(tmp_path: Path) -> None:
    server = LocalServer.open(slow_app(tmp_path, threading.Event()), 0)
    ready = answered(server)
    press_ctrl_c_when(ready)

    server.serve_until_stopped()

    assert ready.is_set()
    assert not accepts_connections(server.port)


def test_ctrl_c_handling_is_put_back_afterwards(tmp_path: Path) -> None:
    before = signal.getsignal(signal.SIGINT)
    server = LocalServer.open(slow_app(tmp_path, threading.Event()), 0)
    press_ctrl_c_when(answered(server))

    server.serve_until_stopped()

    assert signal.getsignal(signal.SIGINT) is before
