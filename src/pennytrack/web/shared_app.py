"""Build the part of the web app that every edition shares (ADR 0033).

``create_app()`` in ``web/app.py`` adds the pages for this computer. The hosted
edition builds its own app from the same shared part.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from flask import Flask, Response, current_app
from flask_wtf.csrf import CSRFProtect

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.web.api import api
from pennytrack.web.edition import EDITION_EXTENSION_KEY, Edition
from pennytrack.web.errors import (
    ExcInfo,
    log_unexpected_error,
    register_error_handlers,
)
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts
from pennytrack.web.navigation import register_navigation
from pennytrack.web.pages import pages
from pennytrack.web.security import register_security_headers

csrf = CSRFProtect()

# Room for the multipart wrapping around an uploaded CSV file. The file itself
# is still held to MAX_IMPORT_BYTES by csv_import.
_UPLOAD_OVERHEAD = 64 * 1024


class PennyTrackFlask(Flask):
    """Flask, logging unexpected errors the way the edition wants."""

    def log_exception(self, exc_info: ExcInfo) -> None:
        """Log an unexpected error, without its message where that is private.

        ``pennytrack serve`` keeps Flask's full traceback for its Terminal.
        """
        if self.extensions[EDITION_EXTENSION_KEY].logs_errors_privately():
            log_unexpected_error(self.logger, exc_info)
        else:
            super().log_exception(exc_info)


def build_shared_app(
    edition: Edition,
    config: Mapping[str, Any],
    guards: Sequence[Callable[[Flask], None]],
) -> Flask:
    """Build an app with the shared pages, the JSON API and their protection.

    Each of ``guards`` registers a check. They run first and in this order, so
    a refused request never reaches the CSRF check, a page or the database.
    """
    app = PennyTrackFlask("pennytrack")
    app.config.update(
        # Tokens last as long as the session, so a page left open still works.
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_SAMESITE="Lax",
        # Larger requests are refused with 413 before they are read.
        MAX_CONTENT_LENGTH=MAX_IMPORT_BYTES + _UPLOAD_OVERHEAD,
    )
    app.config.update(config)
    app.extensions[EDITION_EXTENSION_KEY] = edition
    for register_guard in guards:
        register_guard(app)
    register_security_headers(app)
    csrf.init_app(app)
    # Previewed imports live in memory for the life of the app (ADR 0017).
    app.extensions[EXTENSION_KEY] = ImportDrafts()
    app.register_blueprint(api)
    app.register_blueprint(pages)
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
