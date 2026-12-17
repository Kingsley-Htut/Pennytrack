"""Error handling for the web app (ADR 0013).

Requests under /api/ get a JSON error. Other requests get a small HTML page.
Messages are written for the user; internal details stay in the server log.
"""

from flask import Flask, jsonify, make_response, render_template, request
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException, InternalServerError

from pennytrack.csv_import import CsvImportError
from pennytrack.repository import ExpenseNotFoundError, StorageError
from pennytrack.validation import ValidationError

EXPIRED_FORM_MESSAGE = (
    "This form has expired or could not be checked. This usually happens when "
    "PennyTrack was restarted after the page was opened. Please reload the "
    "page and try again."
)
SERVER_ERROR_MESSAGE = (
    "Something went wrong inside PennyTrack. The details are in the server log."
)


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
        return error_response(404, "Not found", str(error))

    @app.errorhandler(StorageError)
    def storage_problem(error: StorageError) -> ResponseReturnValue:
        return error_response(503, "Database unavailable", str(error))

    @app.errorhandler(InternalServerError)
    def server_error(error: InternalServerError) -> ResponseReturnValue:
        # Flask has already logged the original exception with its traceback.
        return error_response(500, "Server error", SERVER_ERROR_MESSAGE)

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> ResponseReturnValue:
        status = error.code or 500
        message = error.description or error.name
        response = make_response(error_response(status, error.name, message))
        valid_methods = getattr(error, "valid_methods", None)
        if valid_methods:
            response.headers["Allow"] = ", ".join(valid_methods)
        return response
