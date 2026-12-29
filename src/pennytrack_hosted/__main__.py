"""Run the hosted edition: ``python -m pennytrack_hosted``.

The container image starts this. It reads the settings from the host, takes
the port the host names, and stops cleanly when the host asks it to.
"""

import os
import signal
import sys
from collections.abc import Mapping
from types import FrameType

from flask import Flask
from waitress.server import BaseWSGIServer, create_server

from pennytrack.web.edition import Storage
from pennytrack.web.server import LocalServer
from pennytrack_hosted.app import create_hosted_app, no_storage
from pennytrack_hosted.database import (
    DatabaseUnreachableError,
    DatabaseVersionError,
    VersionCheck,
)
from pennytrack_hosted.settings import SettingsError, read_port, read_settings

# Requests answered at the same time.
THREADS = 4


def open_hosted_server(app: Flask, port: int) -> BaseWSGIServer:
    """Take ``port`` on every address of the container, without serving yet."""
    return create_server(
        app,
        host="0.0.0.0",
        port=port,
        threads=THREADS,
        # Waitress would drop the header that says a visitor used HTTPS. The
        # app itself decides which of these headers to believe (app.py).
        clear_untrusted_proxy_headers=False,
        # Do not name the server software to visitors.
        ident=None,
    )


def stop_like_ctrl_c(signum: int, frame: FrameType | None) -> None:
    """Treat the host's request to stop as Ctrl+C, which finishes requests."""
    signal.raise_signal(signal.SIGINT)


def main(environment: Mapping[str, str] = os.environ) -> int:
    """Serve until the host asks to stop. Return the exit code."""
    try:
        settings = read_settings(environment)
        port = read_port(environment)
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 1
    check = VersionCheck(settings.database_url)
    try:
        check.run()
    except DatabaseVersionError as error:
        print(f"PennyTrack cannot start. {error}", file=sys.stderr)
        return 1
    except DatabaseUnreachableError as error:
        # A sleeping database is normal on a free plan, so this is no reason
        # not to start. The check runs again before the first use.
        print(f"{error} PennyTrack starts without it for now.", flush=True)

    def open_storage() -> Storage:
        check.before_use()
        return no_storage()

    app = create_hosted_app(settings, open_storage=open_storage)
    server = LocalServer(open_hosted_server(app, port))
    signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    print("PennyTrack is ready.", flush=True)
    server.serve_until_stopped()
    print("PennyTrack has stopped.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
