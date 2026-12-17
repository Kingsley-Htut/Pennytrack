"""The application factory: builds a configured Flask app for one database."""

import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from flask import Flask
from flask_wtf.csrf import CSRFProtect

from pennytrack.web.api import api
from pennytrack.web.errors import register_error_handlers

csrf = CSRFProtect()


def create_app(
    database_path: Path | str, config: Mapping[str, Any] | None = None
) -> Flask:
    """Build the web app for the SQLite database at ``database_path``.

    ``config`` overrides settings, which lets tests switch on Flask's testing
    mode. The database is not opened here: each request opens its own
    repository on first use (see ``pennytrack.web.context``).
    """
    app = Flask("pennytrack")
    app.config.update(
        DATABASE_PATH=Path(database_path),
        # A new key at every start, never saved to disk (ADR 0013). Forms
        # opened before a restart are rejected with a "reload" message.
        SECRET_KEY=secrets.token_hex(32),
        # Tokens last as long as the session, so a page left open still works.
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config is not None:
        app.config.update(config)
    csrf.init_app(app)
    app.register_blueprint(api)
    register_error_handlers(app)
    return app
