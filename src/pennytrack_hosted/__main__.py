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

from pennytrack.web.server import LocalServer
from pennytrack_hosted.account_deletion import AccountDeletion, DeletedAccounts
from pennytrack_hosted.accounts import PostgresAccounts
from pennytrack_hosted.app import create_hosted_app
from pennytrack_hosted.daily_limits import DailyUses
from pennytrack_hosted.database import (
    DatabaseLoginError,
    DatabaseUnreachableError,
    DatabaseVersionError,
)
from pennytrack_hosted.logs import write_logs
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import RequestDatabase
from pennytrack_hosted.sessions import PostgresSessions, signed_in_account
from pennytrack_hosted.settings import (
    HostedSettings,
    SettingsError,
    read_port,
    read_settings,
)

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


def build_website(settings: HostedSettings) -> tuple[Flask, RequestDatabase]:
    """Build the website and its database, which decides who is signed in."""
    database = RequestDatabase(
        settings.database_url, PostgresStorage, signed_in_account
    )
    deleted = DeletedAccounts(settings.deleted_list_url)
    app = create_hosted_app(
        settings,
        open_storage=database.open_storage,
        accounts=PostgresAccounts(database),
        session_store=PostgresSessions(database),
        note_use=DailyUses(database, signed_in_account),
        delete_account=AccountDeletion(database, deleted, signed_in_account),
        checks={"database": database.answer, "deleted_list": deleted.answer},
    )
    database.register(app)
    return app, database


def main(environment: Mapping[str, str] = os.environ) -> int:
    """Serve until the host asks to stop. Return the exit code."""
    try:
        settings = read_settings(environment)
        port = read_port(environment)
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 1
    app, database = build_website(settings)
    try:
        database.check.run()
    except (DatabaseVersionError, DatabaseLoginError) as error:
        print(f"PennyTrack cannot start. {error}", file=sys.stderr)
        return 1
    except DatabaseUnreachableError as error:
        # A sleeping database is normal on a free plan, so this is no reason
        # not to start. The check runs again before the first use.
        print(f"{error} PennyTrack starts without it for now.", flush=True)
    server = LocalServer(open_hosted_server(app, port))
    signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    print("PennyTrack is ready.", flush=True)
    server.serve_until_stopped()
    database.close()
    print("PennyTrack has stopped.", flush=True)
    return 0


if __name__ == "__main__":
    write_logs()
    sys.exit(main())
