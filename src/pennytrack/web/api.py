"""The JSON API (FR-22). Routes stay thin: read input, call a service, reply."""

from flask import Blueprint, jsonify
from flask.typing import ResponseReturnValue

from pennytrack.web.context import category_service

api = Blueprint("api", __name__, url_prefix="/api")


@api.get("/health")
def health() -> ResponseReturnValue:
    """Report that the app is running and can read its database.

    A database problem raises StorageError, which the error handlers turn
    into a 503 response.
    """
    category_service().list_categories()
    return jsonify(status="ok")
