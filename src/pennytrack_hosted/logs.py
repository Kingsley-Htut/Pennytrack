"""What the website writes in its log, and what it never does (NFR-37, ADR 0049).

One line for each request: the method, the page's pattern, the status and the time.
Never an address that somebody asked for, because it can hold a number or words they
searched for, and never who it was.

Other packages write messages of their own, which can quote anything. Only their name,
the place and the kind of error are kept.
"""

import logging
import sys
import time
from pathlib import PurePath

from flask import Flask, Response, g, request

from pennytrack_hosted.security import SHARED_ENDPOINTS

# The app's own logger has this name, and the ones below it start with it.
OWN = "pennytrack"
# Says how many requests wait, and nothing else.
SAFE = frozenset({"waitress.queue"})
# Anything else was typed by a visitor.
METHODS = frozenset({"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"})


class PrivateFormatter(logging.Formatter):
    """Leaves out the message of every package but our own."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        """Return the line for the log."""
        if record.name.split(".")[0] == OWN or record.name in SAFE:
            return super().format(record)
        error = record.exc_info[0] if record.exc_info else None
        kind = f", {error.__name__}" if error else ""
        place = f"{PurePath(record.pathname).name}:{record.lineno}"
        return (
            f"{self.formatTime(record)} {record.levelname} "
            f"{record.name} at {place}{kind} (its message is left out)"
        )


def write_logs() -> None:
    """Send the log to the host. Only the real server calls this, and once."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(PrivateFormatter())
    logging.getLogger().addHandler(handler)
    # Other packages only when something is wrong.
    logging.getLogger().setLevel(logging.WARNING)
    logging.getLogger(OWN).setLevel(logging.INFO)


def register_request_log(app: Flask) -> None:
    """Write one line for each request, except for shared files and signs of life.

    Register it before everything else. Flask calls what comes after an answer in
    reverse order, so this one sees the final status.
    """

    @app.before_request
    def begin() -> None:
        g.began = time.monotonic()

    @app.after_request
    def write(response: Response) -> Response:
        if request.endpoint in SHARED_ENDPOINTS:
            return response
        rule = request.url_rule.rule if request.url_rule else "(no such page)"
        method = request.method if request.method in METHODS else "(other)"
        spent = round((time.monotonic() - g.began) * 1000)
        app.logger.info("%s %s %s %s ms", method, rule, response.status_code, spent)
        return response
