"""Run the web app for this computer only, with Waitress (ADR 0019, ADR 0026).

Waitress is a pure-Python server meant to be left running, unlike Flask's
development server. The address is fixed at 127.0.0.1, so other computers
cannot connect (NFR-02). There is deliberately no way to choose another one.

``LocalServer`` is used two ways. ``pennytrack serve`` runs it until Ctrl+C,
as in 2.0, and then stops it the same way the app does. The Mac app starts
it on a background thread, waits until it answers, and stops it when the
window closes.
"""

import errno
import json
import os
import signal
import socket
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from types import FrameType, TracebackType

from flask import Flask
from waitress.server import BaseWSGIServer, create_server

HOST = "127.0.0.1"
HEALTH_PATH = "/api/health"
# How often stop() checks whether running requests have finished.
_SWEEP_INTERVAL = 0.05


class PortInUseError(Exception):
    """Another program, often a PennyTrack that is still running, has the port."""


def open_server(app: Flask, port: int) -> BaseWSGIServer:
    """Take ``port`` on 127.0.0.1 for ``app``, without serving requests yet.

    The port is taken before anything is printed, so a busy port is reported
    instead of an address that does not work. Port 0 lets the system pick a
    free port, which the tests use.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "posix":
        # Lets PennyTrack start again at once after a stop, while connections
        # from the last run wind down. It never lets two servers share a port
        # on macOS or Linux. On Windows it would, so it is not set there.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((HOST, port))
    except OSError as exc:
        listener.close()
        if exc.errno == errno.EADDRINUSE:
            raise PortInUseError(f"Port {port} is already in use.") from exc
        raise
    return create_server(app, sockets=[listener])


class ServerNotReadyError(Exception):
    """The server did not answer its health check in time."""


class LocalServer:
    """The web app on 127.0.0.1, on a port it already holds.

    Make one with ``LocalServer.open()``. Then either call
    ``serve_until_stopped()`` to answer requests until Ctrl+C, or
    ``start()`` it on a background thread, ``wait_until_ready()`` and later
    ``stop()`` it. ``stop()`` is safe to call more than once, and also works
    on a server that was never started.
    """

    def __init__(self, server: BaseWSGIServer) -> None:
        self._server = server
        self._thread: threading.Thread | None = None
        self._stopped = False
        # Guards the trigger: once the loop has closed it, nothing may use it.
        self._closing = threading.Lock()
        self._closed = False

    @classmethod
    def open(cls, app: Flask, port: int) -> "LocalServer":
        """Take ``port`` (0 for any free one) on 127.0.0.1 for ``app``.

        Raises ``PortInUseError`` if the port is taken, or ``OSError`` for
        other network problems. Nothing is served until it is run or started.
        """
        return cls(open_server(app, port))

    @property
    def port(self) -> int:
        """The port the server holds, also when it was opened with port 0."""
        return int(self._server.effective_port)

    @property
    def address(self) -> str:
        """The address of the server's home page, such as http://127.0.0.1:8765/."""
        return f"http://{HOST}:{self.port}/"

    def serve_until_stopped(self) -> None:
        """Answer requests until Ctrl+C, then stop as ``stop()`` does.

        Call it on the main thread, which waits while a background thread
        answers requests. Ctrl+C only asks the server to stop, so requests
        that are already running still send their answers. Letting Ctrl+C
        raise KeyboardInterrupt inside Waitress instead could land anywhere,
        even while one of its locks is held, and leave the server hanging or
        stopping with a traceback (Step 21).
        """
        stop_requested = threading.Event()

        def ask_to_stop(signum: int, frame: FrameType | None) -> None:
            stop_requested.set()

        previous = signal.signal(signal.SIGINT, ask_to_stop)
        try:
            try:
                self.start()
                thread = self._thread
                assert thread is not None
                # A short wait, so a server that ends on its own is noticed too.
                while thread.is_alive() and not stop_requested.wait(
                    _SWEEP_INTERVAL * 4
                ):
                    pass
            finally:
                self.stop()
        finally:
            # Only now: a second Ctrl+C during the stop must not break it.
            signal.signal(signal.SIGINT, previous)

    def start(self) -> None:
        """Answer requests on a background thread until ``stop()``."""
        if self._stopped or self._thread is not None:
            raise RuntimeError("A LocalServer can only be started once.")
        # A daemon thread cannot keep the app's process alive on its own if
        # something goes badly wrong; the app still calls stop() when it quits.
        self._thread = threading.Thread(
            target=self._server.run, name="pennytrack-local-server", daemon=True
        )
        self._thread.start()

    def wait_until_ready(
        self,
        timeout: float = 10.0,
        *,
        headers: Mapping[str, str] | None = None,
        interval: float = 0.05,
    ) -> None:
        """Wait until the health check answers "ok", or raise ``ServerNotReadyError``.

        ``headers`` are sent with each check, so a server that needs a cookie
        can be asked properly.
        """
        url = f"http://{HOST}:{self.port}{HEALTH_PATH}"
        request = urllib.request.Request(url, headers=dict(headers or {}))
        # No proxies: a proxy set on the Mac must not stand between the app and
        # its own server.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ServerNotReadyError(
                    f"PennyTrack's local server did not answer within {timeout:g} "
                    "seconds."
                )
            try:
                with opener.open(request, timeout=min(1.0, remaining)) as reply:
                    if json.load(reply) == {"status": "ok"}:
                        return
            except (OSError, ValueError):
                # Not listening yet, refused, timed out, or not the answer
                # expected: try again until the deadline.
                pass
            time.sleep(min(interval, max(deadline - time.monotonic(), 0)))

    def stop(self, timeout: float = 10.0) -> None:
        """Stop answering, close every connection and free the port.

        New connections are refused at once. Requests that are already running
        get up to ``timeout`` seconds to finish and send their answer, so a
        change being saved is completed, not cut off. Idle connections, which
        browsers keep open, are closed without waiting.
        """
        if self._stopped:
            return
        self._stopped = True
        thread = self._thread
        if thread is None:
            self._server.close()
            return
        deadline = time.monotonic() + timeout
        # Waitress's loop runs until it has nothing left to watch. Its sockets
        # must only be closed inside that loop, so the trigger runs the closing
        # there. It is pulled again until every running request has finished.
        while thread.is_alive() and time.monotonic() < deadline:
            self._run_in_loop(self._close_when_idle)
            thread.join(_SWEEP_INTERVAL)
        if thread.is_alive():
            self._run_in_loop(self._close_now)
            thread.join(_SWEEP_INTERVAL * 20)
        if not thread.is_alive():
            # A loop that ended on its own, without the closing above, has
            # left the server open; with the loop gone, it is closed here.
            with self._closing:
                if not self._closed:
                    self._closed = True
                    self._server.close()
        # Waitress only stops its worker threads itself after Ctrl+C.
        self._server.task_dispatcher.shutdown(timeout=timeout)
        if thread.is_alive():
            raise RuntimeError(
                f"PennyTrack's local server did not stop within {timeout:g} seconds."
            )

    def _run_in_loop(self, callback: Callable[[], None]) -> None:
        """Ask Waitress's loop thread to call ``callback``, unless it has closed."""
        with self._closing:
            if not self._closed:
                self._server.trigger.pull_trigger(callback)

    def _close_when_idle(self) -> None:
        """Close idle connections, and the server once none are left.

        Runs in Waitress's loop thread.
        """
        server = self._server
        # No new connections from now on.
        server.accepting = False
        for channel in list(server.active_channels.values()):
            with channel.requests_lock:
                idle = not channel.requests and not channel.total_outbufs_len
            if idle:
                channel.close()
        if not server.active_channels:
            self._close_server()

    def _close_now(self) -> None:
        """Close every connection and the server. Runs in Waitress's loop thread."""
        for channel in list(self._server.active_channels.values()):
            channel.close()
        self._close_server()

    def _close_server(self) -> None:
        """Close the listening socket and the trigger, which ends the loop."""
        with self._closing:
            self._closed = True
            self._server.close()

    def __enter__(self) -> "LocalServer":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()
