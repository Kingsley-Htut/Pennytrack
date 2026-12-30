"""Error handling for the web app (ADR 0013).

Requests under /api/ get a JSON error. Other requests get a small HTML page.
Messages are written for the user. Internal details of an unexpected error
stay in the Terminal window where ``pennytrack serve`` runs; in the Mac app,
which has no Terminal, they go to the app's log file instead, without the
error's message (``log_unexpected_error``, docs/ui-design.md 13.8). Flask's
own errors, such as an unknown address, get PennyTrack's wording instead of
Werkzeug's ("Not Found").
"""

import logging
import traceback
from pathlib import PurePath
from types import TracebackType

from flask import Flask, jsonify, make_response, render_template, request
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException, InternalServerError

from pennytrack.csv_import import MAX_IMPORT_BYTES, CsvImportError
from pennytrack.repository import (
    ExpenseChangedError,
    ExpenseNotFoundError,
    LimitReachedError,
    StorageError,
)
from pennytrack.validation import ValidationError
from pennytrack.web.edition import edition

EXPIRED_FORM_MESSAGE = (
    "This form has expired or could not be checked. This usually happens when "
    "PennyTrack was restarted after the page was opened. Please reload the "
    "page and try again."
)
SERVER_ERROR_TITLE = "Something went wrong"
SERVER_ERROR_MESSAGE = (
    "PennyTrack ran into an unexpected problem. The details are in the Terminal "
    "window where PennyTrack is running. Go back and try again."
)
APP_SERVER_ERROR_MESSAGE = (
    "PennyTrack ran into an unexpected problem. The details are in the log "
    "file, which Help > Show Log File in Finder shows. Go back and try again."
)
PAGE_NOT_FOUND = (
    "Page not found",
    "There is no page at this address. Check the address, or choose a page below.",
)
API_NOT_FOUND = (
    "Not found",
    "There is nothing at this address in the API. docs/api.md lists every address.",
)
# Flask's other errors, by status. Any status not listed keeps Werkzeug's text.
HTTP_ERRORS = {
    400: (
        "Bad request",
        "PennyTrack could not read this request. Go back, reload the page and "
        "try again.",
    ),
    405: (
        "Not allowed here",
        "This address does not accept this kind of request.",
    ),
    413: (
        "File too large",
        "The file is too large. PennyTrack imports CSV files of up to "
        f"{MAX_IMPORT_BYTES // (1024 * 1024)} MiB.",
    ),
}


def wants_json() -> bool:
    """Return True when the current request is for the JSON API."""
    return request.path == "/api" or request.path.startswith("/api/")


def error_response(status: int, title: str, message: str) -> ResponseReturnValue:
    """Build an error response in the format the current request expects."""
    if wants_json():
        body = {"status": status, "title": title, "message": message}
        return jsonify(error=body), status
    page = render_template("error.html", status=status, title=title, message=message)
    return page, status


def register_error_handlers(app: Flask) -> None:
    """Attach PennyTrack's error handlers to ``app``."""

    @app.errorhandler(CSRFError)
    def form_expired(error: CSRFError) -> ResponseReturnValue:
        return error_response(400, "Form expired", edition().expired_form_message)

    @app.errorhandler(ValidationError)
    def invalid_input(error: ValidationError) -> ResponseReturnValue:
        return error_response(400, "Invalid input", str(error))

    @app.errorhandler(CsvImportError)
    def import_refused(error: CsvImportError) -> ResponseReturnValue:
        return error_response(400, "Import refused", str(error))

    @app.errorhandler(ExpenseNotFoundError)
    def expense_not_found(error: ExpenseNotFoundError) -> ResponseReturnValue:
        return error_response(404, "Expense not found", str(error))

    @app.errorhandler(ExpenseChangedError)
    def expense_changed(error: ExpenseChangedError) -> ResponseReturnValue:
        return error_response(409, "Expense changed", str(error))

    @app.errorhandler(LimitReachedError)
    def limit_reached(error: LimitReachedError) -> ResponseReturnValue:
        status = 409 if error.seconds is None else 429
        response = make_response(error_response(status, "Limit reached", str(error)))
        if error.seconds is not None:
            response.headers["Retry-After"] = str(error.seconds)
        return response

    @app.errorhandler(StorageError)
    def storage_problem(error: StorageError) -> ResponseReturnValue:
        return error_response(503, "Database unavailable", str(error))

    @app.errorhandler(InternalServerError)
    def server_error(error: InternalServerError) -> ResponseReturnValue:
        # The error is already logged: by Flask for the Terminal, or by
        # log_unexpected_error in the app.
        message = edition().server_error_message()
        return error_response(500, SERVER_ERROR_TITLE, message)

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> ResponseReturnValue:
        status = error.code or 500
        if status == 404:
            title, message = API_NOT_FOUND if wants_json() else PAGE_NOT_FOUND
        else:
            fallback = (error.name, error.description or error.name)
            title, message = HTTP_ERRORS.get(status, fallback)
        response = make_response(error_response(status, title, message))
        valid_methods = getattr(error, "valid_methods", None)
        if valid_methods:
            response.headers["Allow"] = ", ".join(valid_methods)
        return response


ExcInfo = (
    tuple[type[BaseException], BaseException, TracebackType] | tuple[None, None, None]
)


def log_unexpected_error(logger: logging.Logger, exc_info: ExcInfo) -> None:
    """Log an unexpected error in the app: its kind and where it happened.

    The error's message is left out, because it can hold what was typed and
    the app's log never holds expense data (FR-36). The address is logged as
    its route pattern, such as ``/expenses/<expense_id>/edit``, for the same
    reason. Each place is a file (with its folder), a line and a function.
    """
    kind = exc_info[0].__name__ if exc_info[0] is not None else "unknown error"
    rule = request.url_rule.rule if request.url_rule is not None else "(no route)"
    places = [
        f"  {'/'.join(PurePath(frame.filename).parts[-2:])}:{frame.lineno} "
        f"in {frame.name}"
        for frame in traceback.extract_tb(exc_info[2])
    ]
    logger.error(
        "Unexpected error on %s %s: %s\n%s",
        request.method,
        rule,
        kind,
        "\n".join(places),
    )
