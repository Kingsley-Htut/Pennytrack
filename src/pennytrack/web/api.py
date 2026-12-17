"""The JSON API (FR-22, ADR 0014).

Routes stay thin: read the request, call a service, shape the JSON reply.
Requests that change data must send the CSRF token in an X-CSRFToken header.
"""

from typing import Any

from flask import Blueprint, Response, jsonify, request, url_for
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import generate_csrf

from pennytrack.web.context import category_service, expense_service
from pennytrack.web.paging import paginate
from pennytrack.web.schemas import (
    check_fields,
    expense_to_json,
    json_object,
    parse_expense_fields,
    parse_list_query,
)

api = Blueprint("api", __name__, url_prefix="/api")


def json_body() -> dict[str, Any]:
    """Return the request body, which must be a JSON object."""
    return json_object(request.get_json(silent=True))


def created(body: dict[str, Any], location: str | None = None) -> Response:
    """Return a 201 Created response, with the new item's address if it has one."""
    response = jsonify(body)
    response.status_code = 201
    if location is not None:
        response.headers["Location"] = location
    return response


@api.get("/health")
def health() -> ResponseReturnValue:
    """Report that the app is running and can read its database.

    A database problem raises StorageError, which the error handlers turn
    into a 503 response.
    """
    category_service().list_categories()
    return jsonify(status="ok")


@api.get("/csrf-token")
def csrf_token() -> ResponseReturnValue:
    """Give a script the token it must send with requests that change data."""
    response = jsonify(csrf_token=generate_csrf())
    response.headers["Cache-Control"] = "no-store"
    return response


@api.get("/expenses")
def list_expenses() -> ResponseReturnValue:
    """List expenses with optional search, filters, sort and paging."""
    query = parse_list_query(request.args)
    page = paginate(expense_service().find_expenses(**query.filters), query.page)
    return jsonify(
        expenses=[expense_to_json(expense) for expense in page.items],
        page=page.number,
        per_page=page.per_page,
        total=page.total,
        pages=page.pages,
    )


@api.post("/expenses")
def add_expense() -> ResponseReturnValue:
    """Add an expense; the reply says where it now lives."""
    fields = parse_expense_fields(json_body(), partial=False)
    expense = expense_service().add_expense(**fields)
    location = url_for("api.get_expense", expense_id=expense.id)
    return created(expense_to_json(expense), location)


@api.get("/expenses/<expense_id>")
def get_expense(expense_id: str) -> ResponseReturnValue:
    """Return one expense."""
    return jsonify(expense_to_json(expense_service().get_expense(expense_id)))


@api.patch("/expenses/<expense_id>")
def update_expense(expense_id: str) -> ResponseReturnValue:
    """Change only the fields given in the body."""
    fields = parse_expense_fields(json_body(), partial=True)
    expense = expense_service().update_expense(expense_id, **fields)
    return jsonify(expense_to_json(expense))


@api.delete("/expenses/<expense_id>")
def delete_expense(expense_id: str) -> ResponseReturnValue:
    """Delete an expense and return what was deleted."""
    return jsonify(expense_to_json(expense_service().delete_expense(expense_id)))


@api.get("/categories")
def list_categories() -> ResponseReturnValue:
    """List default, custom and in-use categories, sorted ignoring case."""
    return jsonify(categories=category_service().list_categories())


@api.post("/categories")
def add_category() -> ResponseReturnValue:
    """Add a custom category."""
    data = json_body()
    check_fields(data, ("name",), ("name",))
    return created({"name": category_service().add_category(data["name"])})
