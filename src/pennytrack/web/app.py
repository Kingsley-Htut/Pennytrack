"""The application factory: builds the local web app for one database."""

import datetime
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from flask import Flask

from pennytrack.web.backups_pages import backups
from pennytrack.web.desktop_pages import desktop_pages
from pennytrack.web.import_1_0 import import_1_0
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts
from pennytrack.web.local_edition import LocalEdition
from pennytrack.web.security import register_host_check, register_launch_check
from pennytrack.web.shared_app import build_shared_app


def create_app(
    database_path: Path | str, config: Mapping[str, Any] | None = None
) -> Flask:
    """Build the web app for the SQLite database at ``database_path``.

    ``config`` overrides settings, which lets tests switch on Flask's testing
    mode and fix today's date. The database is not opened here: each request
    opens its own repository on first use (see ``pennytrack.web.context``).
    """
    settings: dict[str, Any] = {
        "DATABASE_PATH": Path(database_path),
        # A new key at every start, never saved to disk (ADR 0013). Forms
        # opened before a restart are rejected with a "reload" message.
        "SECRET_KEY": secrets.token_hex(32),
        # The clock is configuration, so tests can fix "today" (NFR-10).
        "TODAY": datetime.date.today,
        "NOW": lambda: datetime.datetime.now(datetime.UTC),
        # A missing database is created on first use, as in the menu.
        # "pennytrack serve" switches this off once it has made the database,
        # so one that disappears later is reported, not replaced (ADR 0023).
        "CREATE_MISSING_DATABASE": True,
        # The Mac app sets a new secret at each launch (ADR 0026). None, as in
        # "pennytrack serve", leaves the app as it was in 2.0.
        "LAUNCH_SECRET": None,
        # The Mac app's save dialog and other Mac actions, its log file, its
        # backups folder and any 1.0 data in its data folder (web/desktop.py).
        # None, as in "pennytrack serve", keeps the 2.0 behaviour.
        "DESKTOP_ACTIONS": None,
        "LOG_FILE": None,
        "BACKUPS_FOLDER": None,
        "JSON_DATA": None,
        "BACKUP_PROBLEM": None,
    }
    settings.update(config or {})
    # A request from another website's address is refused before any other
    # check runs (ADR 0021), and then a request from outside the app's own
    # window (ADR 0026).
    guards = (register_host_check, register_launch_check)
    app = build_shared_app(LocalEdition(), settings, guards)
    # Previewed imports live in memory for the life of the app (ADR 0017).
    app.extensions[EXTENSION_KEY] = ImportDrafts()
    app.register_blueprint(desktop_pages)
    app.register_blueprint(import_1_0)
    app.register_blueprint(backups)
    return app
