"""Say whether the databases answer, for the operator only (ADR 0049).

The host asks ``/health/live`` every few seconds (app.py), which never uses a database.
This is the other question. Asking it wakes a free database, and that uses up its free
hours, so it needs a key. Without the right one there is no such page, and no database
is asked.
"""

import hmac
import time
from collections.abc import Callable, Mapping

from flask import Flask, abort, current_app, jsonify, request
from flask.typing import ResponseReturnValue

from pennytrack.repository import StorageError

DATABASE_PATH = "/health/database"
# Each raises StorageError if its database cannot be used.
Checks = Mapping[str, Callable[[], None]]


def register_database_check(app: Flask, key: str, checks: Checks) -> None:
    """Add the address to ``app``."""
    expected = f"Bearer {key}".encode()

    @app.get(DATABASE_PATH)
    def database_health() -> ResponseReturnValue:
        given = request.headers.get("Authorization", "").encode()
        # Takes the same time however much of a guess is right.
        if not hmac.compare_digest(given, expected):
            abort(404)
        times = {name: milliseconds(name, check) for name, check in checks.items()}
        good = bool(times) and None not in times.values()
        status = "ok" if good else "unavailable"
        return jsonify(status=status, milliseconds=times), 200 if good else 503


def milliseconds(name: str, check: Callable[[], None]) -> int | None:
    """Return how long a database took to answer, or None if it cannot be used."""
    began = time.monotonic()
    try:
        check()
    except StorageError as error:
        # The words of these errors are our own.
        current_app.logger.warning("The health check failed: %s (%s)", name, error)
        return None
    return round((time.monotonic() - began) * 1000)
