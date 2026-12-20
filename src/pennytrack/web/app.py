"""The application factory: builds a configured Flask app for one database."""

import datetime
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from flask import Flask, Response, current_app
from flask_wtf.csrf import CSRFProtect

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.web.api import api
from pennytrack.web.backups_pages import backups
from pennytrack.web.desktop import DESKTOP_ACTIONS
from pennytrack.web.desktop_pages import desktop_pages
from pennytrack.web.errors import (
    ExcInfo,
    log_unexpected_error,
    register_error_handlers,
)
from pennytrack.web.import_1_0 import import_1_0
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts
from pennytrack.web.navigation import register_navigation
from pennytrack.web.pages import pages
from pennytrack.web.security import (
    register_host_check,
    register_launch_check,
    register_security_headers,
)

csrf = CSRFProtect()


class PennyTrackFlask(Flask):
    """Flask, logging unexpected errors the app's way inside the Mac app."""

    def log_exception(self, exc_info: ExcInfo) -> None:
        """Log an unexpected error: in the app without its message.

        ``pennytrack serve`` keeps Flask's full traceback for its Terminal.
        """
        if self.config.get(DESKTOP_ACTIONS) is None:
            super().log_exception(exc_info)
        else:
            log_unexpected_error(self.logger, exc_info)


# Room for the multipart wrapping around an uploaded CSV file. The file itself
# is still held to MAX_IMPORT_BYTES by csv_import.
_UPLOAD_OVERHEAD = 64 * 1024


def create_app(
    database_path: Path | str, config: Mapping[str, Any] | None = None
) -> Flask:
    """Build the web app for the SQLite database at ``database_path``.

    ``config`` overrides settings, which lets tests switch on Flask's testing
    mode and fix today's date. The database is not opened here: each request
    opens its own repository on first use (see ``pennytrack.web.context``).
    """
    app = PennyTrackFlask("pennytrack")
    app.config.update(
        DATABASE_PATH=Path(database_path),
        # A new key at every start, never saved to disk (ADR 0013). Forms
        # opened before a restart are rejected with a "reload" message.
        SECRET_KEY=secrets.token_hex(32),
        # Tokens last as long as the session, so a page left open still works.
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_SAMESITE="Lax",
        # Larger requests are refused with 413 before they are read.
        MAX_CONTENT_LENGTH=MAX_IMPORT_BYTES + _UPLOAD_OVERHEAD,
        # The clock is configuration, so tests can fix "today" (NFR-10).
        TODAY=datetime.date.today,
        # A missing database is created on first use, as in the menu.
        # "pennytrack serve" switches this off once it has made the database,
        # so one that disappears later is reported, not replaced (ADR 0023).
        CREATE_MISSING_DATABASE=True,
        # The Mac app sets a new secret at each launch (ADR 0026). None, as in
        # "pennytrack serve", leaves the app as it was in 2.0.
        LAUNCH_SECRET=None,
        # The Mac app's save dialog and other Mac actions, its log file, its
        # backups folder and any 1.0 data in its data folder (web/desktop.py).
        # None, as in "pennytrack serve", keeps the 2.0 behaviour.
        DESKTOP_ACTIONS=None,
        LOG_FILE=None,
        BACKUPS_FOLDER=None,
        JSON_DATA=None,
        BACKUP_PROBLEM=None,
    )
    if config is not None:
        app.config.update(config)
    # Before CSRFProtect, so a request from another website's address is
    # refused before any other check runs (ADR 0021), and then a request from
    # outside the app's own window (ADR 0026).
    register_host_check(app)
    register_launch_check(app)
    register_security_headers(app)
    csrf.init_app(app)
    # Previewed imports live in memory for the life of the app (ADR 0017).
    app.extensions[EXTENSION_KEY] = ImportDrafts()
    app.register_blueprint(api)
    app.register_blueprint(pages)
    app.register_blueprint(desktop_pages)
    app.register_blueprint(import_1_0)
    app.register_blueprint(backups)
    register_error_handlers(app)
    register_navigation(app)
    app.add_url_rule("/favicon.ico", "favicon", favicon)
    return app


def favicon() -> Response:
    """Send the tab icon from the address that browsers try by default.

    Every page also links to it, but a browser may still ask for
    /favicon.ico, and that would otherwise be a 404 error.
    """
    return current_app.send_static_file("favicon.ico")
