"""Error handling for the web app (ADR 0013).

Requests under /api/ get a JSON error. Other requests get a small HTML page.
Messages are written for the user; internal details stay in the Terminal
window where PennyTrack runs. Flask's own errors, such as an unknown address,
get PennyTrack's wording instead of Werkzeug's ("Not Found").
"""

from flask import Flask, jsonify, make_response, render_template, request
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException, InternalServerError

from pennytrack.csv_import import MAX_IMPORT_BYTES, CsvImportError
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.validation import ValidationError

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
        return error_response(400, "Form expired", EXPIRED_FORM_MESSAGE)

    @app.errorhandler(ValidationError)
    def invalid_input(error: ValidationError) -> ResponseReturnValue:
        return error_response(400, "Invalid input", str(error))

    @app.errorhandler(CsvImportError)
    def import_refused(error: CsvImportError) -> ResponseReturnValue:
        return error_response(400, "Import refused", str(error))

    @app.errorhandler(ExpenseNotFoundError)
    def expense_not_found(error: ExpenseNotFoundError) -> ResponseReturnValue:
        return error_response(404, "Expense not found", str(error))

    @app.errorhandler(StorageError)
    def storage_problem(error: StorageError) -> ResponseReturnValue:
        return error_response(503, "Database unavailable", str(error))

    @app.errorhandler(InternalServerError)
    def server_error(error: InternalServerError) -> ResponseReturnValue:
        # Flask has already logged the original exception with its traceback.
        return error_response(500, SERVER_ERROR_TITLE, SERVER_ERROR_MESSAGE)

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
