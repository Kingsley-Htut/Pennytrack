"""The local server on a background thread: start, wait, stop (ADR 0026).

``pennytrack serve`` runs the server on the main thread until Ctrl+C
(tests/test_serve.py). The Mac app instead starts it on a background thread,
waits until it answers, and stops it when the window closes. These tests use
a real Waitress server on a free port and real HTTP.
"""

import http.client
import socket
import threading
import time
from pathlib import Path

import pytest
from flask import Flask, abort, request

from pennytrack.web import create_app
from pennytrack.web.server import (
    HOST,
    LocalServer,
    PortInUseError,
    ServerNotReadyError,
)


def get(server: LocalServer, path: str) -> tuple[int, bytes]:
    """Send one GET request to ``server`` and return the status and body."""
    connection = http.client.HTTPConnection(HOST, server.port, timeout=5)
    try:
        connection.request("GET", path)
        reply = connection.getresponse()
        return reply.status, reply.read()
    finally:
        connection.close()


def port_is_free(port: int) -> bool:
    """Return True if PennyTrack's server could take ``port`` again.

    Like the server (``open_server``), the probe allows the address to be
    reused, because connections the server closed linger for a while.
    """
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return False
        return True


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return create_app(tmp_path / "web.db")


@pytest.fixture
def server(app: Flask):
    local = LocalServer.open(app, 0)
    yield local
    local.stop()


# --- Opening ---


def test_port_zero_gives_a_free_port_on_127_0_0_1(server: LocalServer) -> None:
    assert 0 < server.port < 65536
    assert server.address == f"http://127.0.0.1:{server.port}/"


def test_a_given_port_is_used(app: Flask) -> None:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        port = probe.getsockname()[1]
    with LocalServer.open(app, port) as local:
        assert local.port == port


def test_a_taken_port_is_refused(app: Flask) -> None:
    with socket.socket() as other:
        other.bind((HOST, 0))
        other.listen()
        port = other.getsockname()[1]
        with pytest.raises(PortInUseError, match=f"Port {port} is already in use"):
            LocalServer.open(app, port)


# --- Starting and waiting ---


def test_a_started_server_answers_the_health_check_and_pages(
    server: LocalServer,
) -> None:
    server.start()
    server.wait_until_ready(timeout=10)
    status, body = get(server, "/api/health")
    assert (status, body) == (200, b'{"status":"ok"}\n')
    status, body = get(server, "/")
    assert status == 200
    assert b"<h1>Dashboard</h1>" in body


def test_waiting_for_a_server_that_was_never_started_times_out(
    server: LocalServer,
) -> None:
    started = time.monotonic()
    with pytest.raises(ServerNotReadyError, match="did not answer within 0.5"):
        server.wait_until_ready(timeout=0.5)
    assert time.monotonic() - started < 5


def test_an_answer_other_than_ok_is_not_ready(tmp_path: Path) -> None:
    unhealthy = Flask("unhealthy")
    unhealthy.add_url_rule("/api/health", "health", lambda: {"status": "starting"})
    with LocalServer.open(unhealthy, 0) as local:
        local.start()
        with pytest.raises(ServerNotReadyError):
            local.wait_until_ready(timeout=0.5)


def test_the_health_check_sends_the_given_headers() -> None:
    guarded = Flask("guarded")

    @guarded.get("/api/health")
    def health() -> dict[str, str]:
        if not request.headers.get("Cookie") == "pennytrack_launch=secret":
            abort(403)
        return {"status": "ok"}

    with LocalServer.open(guarded, 0) as local:
        local.start()
        with pytest.raises(ServerNotReadyError):
            local.wait_until_ready(timeout=0.5)
        local.wait_until_ready(
            timeout=10, headers={"Cookie": "pennytrack_launch=secret"}
        )


def test_a_server_can_only_be_started_once(server: LocalServer) -> None:
    server.start()
    with pytest.raises(RuntimeError, match="only be started once"):
        server.start()


def test_a_stopped_server_cannot_be_started(server: LocalServer) -> None:
    server.stop()
    with pytest.raises(RuntimeError, match="only be started once"):
        server.start()


# --- Stopping ---


def test_stop_frees_the_port_and_ends_the_thread(server: LocalServer) -> None:
    server.start()
    server.wait_until_ready(timeout=10)
    port = server.port
    server.stop()
    assert port_is_free(port)
    assert not any(
        thread.name == "pennytrack-local-server" and thread.is_alive()
        for thread in threading.enumerate()
    )


def test_stop_does_not_wait_for_idle_connections(server: LocalServer) -> None:
    """A browser keeps connections open; stop must not wait for them."""
    server.start()
    server.wait_until_ready(timeout=10)
    idle = http.client.HTTPConnection(HOST, server.port, timeout=5)
    try:
        idle.request("GET", "/api/health")
        assert idle.getresponse().read() == b'{"status":"ok"}\n'
        started = time.monotonic()
        server.stop(timeout=10)
        assert time.monotonic() - started < 5
    finally:
        idle.close()
    assert port_is_free(server.port)


def test_a_running_request_finishes_before_stop_returns(tmp_path: Path) -> None:
    slow = Flask("slow")
    finished = threading.Event()

    @slow.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @slow.get("/save")
    def save() -> str:
        time.sleep(0.5)
        finished.set()
        return "saved"

    answers: list[tuple[int, bytes]] = []
    with LocalServer.open(slow, 0) as local:
        local.start()
        local.wait_until_ready(timeout=10)
        sender = threading.Thread(target=lambda: answers.append(get(local, "/save")))
        sender.start()
        time.sleep(0.1)
        local.stop(timeout=10)
        assert finished.is_set()
        sender.join(5)
    assert answers == [(200, b"saved")]


def test_a_request_that_takes_too_long_is_cut_off_at_the_timeout() -> None:
    stuck = Flask("stuck")
    release = threading.Event()

    @stuck.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @stuck.get("/wait")
    def wait() -> str:
        release.wait(10)
        return "late"

    errors: list[BaseException] = []

    def send() -> None:
        try:
            get(local, "/wait")
        except OSError as error:
            errors.append(error)

    local = LocalServer.open(stuck, 0)
    local.start()
    local.wait_until_ready(timeout=10)
    sender = threading.Thread(target=send)
    sender.start()
    time.sleep(0.1)
    started = time.monotonic()
    try:
        local.stop(timeout=0.5)
    finally:
        release.set()
    sender.join(5)
    assert time.monotonic() - started < 5
    assert errors, "the waiting request should have been disconnected"
    assert port_is_free(local.port)


def test_stop_is_safe_to_call_twice(server: LocalServer) -> None:
    server.start()
    server.wait_until_ready(timeout=10)
    server.stop()
    server.stop()


def test_a_server_that_was_never_started_can_be_stopped(app: Flask) -> None:
    local = LocalServer.open(app, 0)
    port = local.port
    local.stop()
    assert port_is_free(port)


def test_a_stopped_server_refuses_connections(server: LocalServer) -> None:
    server.start()
    server.wait_until_ready(timeout=10)
    server.stop()
    with pytest.raises(OSError):
        get(server, "/api/health")


def test_leaving_a_with_block_stops_the_server(app: Flask) -> None:
    with LocalServer.open(app, 0) as local:
        local.start()
        local.wait_until_ready(timeout=10)
        port = local.port
    assert port_is_free(port)
