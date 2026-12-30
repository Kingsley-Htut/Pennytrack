"""The JSON API (FR-22, ADR 0014, ADR 0015, ADR 0018).

Routes stay thin: read the request, call a service, shape the reply.
Requests that change data must send the CSRF token in an X-CSRFToken header.
"""

from typing import Any

from flask import Blueprint, Response, jsonify, request, url_for
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import generate_csrf

from pennytrack import __version__
from pennytrack.csv_import import MAX_IMPORT_BYTES, decode_import_bytes, plan_import
from pennytrack.models import Expense
from pennytrack.queries import ExpenseQuestion
from pennytrack.repository import ExpenseChangedError
from pennytrack.validation import ValidationError
from pennytrack.web.context import (
    budget_service,
    category_service,
    expense_queries,
    expense_service,
    repository,
    settings_service,
    today,
)
from pennytrack.web.downloads import csv_download
from pennytrack.web.edition import edition
from pennytrack.web.paging import find_page
from pennytrack.web.schemas import (
    budget_change_to_json,
    budget_status_to_json,
    check_fields,
    expense_to_json,
    groups_to_json,
    import_plan_to_json,
    json_object,
    parse_budget_fields,
    parse_date_range,
    parse_expense_fields,
    parse_flag,
    parse_list_query,
    parse_month,
    summary_to_json,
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


def expense_json(expense: Expense) -> dict[str, str]:
    """Return an expense as JSON, with its version where the edition has one."""
    stamp = edition().expense_stamp(repository(), expense.id)
    version = {} if stamp is None else {"version": stamp}
    return {**expense_to_json(expense), **version}


def refuse_outdated(expense_id: str, version: object) -> None:
    """Refuse a change that was made for another version of the expense."""
    if version is None:
        return
    expense = expense_service().get_expense(expense_id)
    if version != edition().expense_stamp(repository(), expense.id):
        raise ExpenseChangedError(expense.id)


def read_upload(*form_fields: str) -> str:
    """Return the uploaded CSV file as text, refusing unknown form fields."""
    allowed = {"file", "csrf_token", *form_fields}
    sent = (*request.form, *request.files)
    unknown = sorted(name for name in sent if name not in allowed)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(unknown)}.")
    upload = request.files.get("file")
    if upload is None:
        raise ValidationError("Send the CSV file in a form field named 'file'.")
    # Read one byte past the limit so that a file that is too large is noticed.
    return decode_import_bytes(upload.stream.read(MAX_IMPORT_BYTES + 1))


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
    page = find_page(expense_queries(), ExpenseQuestion(**query.filters), query.page)
    return jsonify(
        expenses=[expense_json(expense) for expense in page.items],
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
    return created(expense_json(expense), location)


@api.get("/expenses/<expense_id>")
def get_expense(expense_id: str) -> ResponseReturnValue:
    """Return one expense."""
    return jsonify(expense_json(expense_service().get_expense(expense_id)))


@api.patch("/expenses/<expense_id>")
def update_expense(expense_id: str) -> ResponseReturnValue:
    """Change only the fields given in the body."""
    body = json_body()
    if edition().checks_versions():
        refuse_outdated(expense_id, body.pop("version", None))
    fields = parse_expense_fields(body, partial=True)
    expense = expense_service().update_expense(expense_id, **fields)
    return jsonify(expense_json(expense))


@api.delete("/expenses/<expense_id>")
def delete_expense(expense_id: str) -> ResponseReturnValue:
    """Delete an expense and return what was deleted."""
    if edition().checks_versions():
        refuse_outdated(expense_id, request.args.get("version"))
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


def settings_json() -> dict[str, str | None]:
    """Return the settings, with the version and more for information."""
    return {
        "currency_symbol": settings_service().currency_symbol(),
        **edition().api_settings(),
        "version": __version__,
    }


@api.get("/settings")
def get_settings() -> ResponseReturnValue:
    """Return the settings (FR-21). The symbol is for display only."""
    return jsonify(settings_json())


@api.patch("/settings")
def update_settings() -> ResponseReturnValue:
    """Change the currency symbol, the one setting that can be changed."""
    data = json_body()
    check_fields(data, ("currency_symbol",), ("currency_symbol",))
    settings_service().set_currency_symbol(data["currency_symbol"])
    return jsonify(settings_json())


@api.get("/budgets")
def list_budgets() -> ResponseReturnValue:
    """Return the status of every budget in a month (default: this month)."""
    month = parse_month(request.args, today())
    statuses = budget_service().statuses(month)
    return jsonify(
        month=str(month),
        budgets=[budget_status_to_json(status) for status in statuses],
    )


@api.get("/budgets/changes")
def list_budget_changes() -> ResponseReturnValue:
    """Return every stored budget change, oldest month first."""
    changes = budget_service().list_changes()
    return jsonify(changes=[budget_change_to_json(change) for change in changes])


@api.post("/budgets")
def set_budget() -> ResponseReturnValue:
    """Set a budget from a month onward; earlier months keep their amounts."""
    fields = parse_budget_fields(json_body(), today(), stop=False)
    return jsonify(budget_change_to_json(budget_service().set_budget(**fields)))


@api.post("/budgets/stop")
def stop_budget() -> ResponseReturnValue:
    """Stop a budget from a month onward."""
    fields = parse_budget_fields(json_body(), today(), stop=True)
    return jsonify(budget_change_to_json(budget_service().stop_budget(**fields)))


@api.get("/reports")
def report() -> ResponseReturnValue:
    """Return the summary, category totals and monthly totals for a date range."""
    figures = expense_queries().report(**parse_date_range(request.args))
    return jsonify(
        summary=summary_to_json(figures.summary),
        by_category=groups_to_json(figures.categories, "category"),
        by_month=groups_to_json(figures.months, "month"),
    )


@api.get("/export")
def export_csv() -> ResponseReturnValue:
    """Download expenses as CSV. Nothing is written on the server (FR-10)."""
    limits = parse_date_range(request.args)
    edition().begin_export()
    expenses = expense_service().find_expenses(**limits)
    return csv_download(expenses)


@api.post("/import/preview")
def preview_import() -> ResponseReturnValue:
    """Check a CSV file and show what an import would do. Nothing is saved."""
    text = read_upload()
    edition().begin_file()
    stored = expense_service().list_expenses()
    plan = plan_import(text, stored, edition().check_text)
    return jsonify(import_plan_to_json(plan))


@api.post("/import")
def import_csv() -> ResponseReturnValue:
    """Import a CSV file: every row or none."""
    text = read_upload("include_duplicates")
    include = parse_flag(
        request.form.get("include_duplicates", "false"), "include_duplicates"
    )
    edition().begin_file()
    edition().begin_import(repository())
    stored = expense_service().list_expenses()
    plan = plan_import(text, stored, edition().check_text)
    result = edition().import_expenses(repository(), plan, include_duplicates=include)
    return jsonify(
        imported=len(result.imported),
        ids=[expense.id for expense in result.imported],
        **edition().api_import_result(result),
    )
