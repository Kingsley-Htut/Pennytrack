"""Run the web app for this computer only, with Waitress (ADR 0019).

Waitress is a pure-Python server meant to be left running, unlike Flask's
development server. The address is fixed at 127.0.0.1, so other computers
cannot connect (NFR-02). There is deliberately no way to choose another one.
"""

import errno
import os
import socket

from flask import Flask
from waitress.server import BaseWSGIServer, create_server

HOST = "127.0.0.1"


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


def serve_until_stopped(server: BaseWSGIServer) -> None:
    """Answer requests until Ctrl+C, then close the server."""
    # Waitress catches the KeyboardInterrupt that Ctrl+C raises and returns.
    server.run()
    server.close()
