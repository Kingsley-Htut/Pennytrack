"""The expense pages of the web app (FR-01 to FR-07, docs/ui-design.md).

Routes stay thin: they read the query string or the form, call the services
directly (ADR 0005) and render a template. Pages that change data accept
POST only, need the CSRF token (Flask-WTF) and redirect afterwards, so
refreshing the next page never repeats the change.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from pennytrack.models import Expense
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_text,
)
from pennytrack.web.context import category_service, expense_service, today
from pennytrack.web.navigation import page_url
from pennytrack.web.paging import Page, paginate
from pennytrack.web.schemas import money, parse_list_query

pages = Blueprint("pages", __name__)

FILTER_NAMES = ("q", "start", "end", "category", "min", "max")
DEFAULT_ORDER = {"sort": "date", "order": "desc"}
SORT_CAPTIONS = {
    ("date", "desc"): "date, newest first",
    ("date", "asc"): "date, oldest first",
    ("amount", "desc"): "amount, highest first",
    ("amount", "asc"): "amount, lowest first",
}
FORM_FIELDS = ("date", "amount", "category", "description")


@dataclass(frozen=True)
class SortLink:
    """A column heading link that sorts the list, and the column's sort state."""

    url: str
    aria_sort: str | None


@dataclass(frozen=True)
class Pager:
    """The rows shown on this page and links to the neighbouring pages."""

    first: int
    last: int
    previous_url: str | None
    next_url: str | None
    first_page_url: str


@pages.app_template_filter("amount")
def format_amount(amount: Decimal) -> str:
    """Show an amount with two decimal places and thousands separators."""
    return f"{amount:,.2f}"


def list_parameters(args: Mapping[str, str]) -> dict[str, str]:
    """Return the non-empty list parameters, sorted newest first by default."""
    given = {name: value.strip() for name, value in args.items() if value.strip()}
    return {**DEFAULT_ORDER, **given}


def list_url(params: Mapping[str, str], **changes: object) -> str:
    """Return the list's address with some parameters changed or removed."""
    merged = {**params, **changes}
    return url_for("pages.expenses", **{k: v for k, v in merged.items() if v})


def sort_link(params: Mapping[str, str], field: str) -> SortLink:
    """Link a column heading: a second click on the sorted column reverses it."""
    if params["sort"] == field:
        descending = params["order"] == "desc"
        order = "asc" if descending else "desc"
        state = "descending" if descending else "ascending"
        return SortLink(list_url(params, sort=field, order=order, page=None), state)
    return SortLink(list_url(params, sort=field, order="desc", page=None), None)


def pager(params: Mapping[str, str], page: Page[Expense]) -> Pager:
    """Describe the visible rows and link to the previous and next pages."""
    first = (page.number - 1) * page.per_page + 1
    has_previous = 1 < page.number <= page.pages
    has_next = page.number < page.pages
    return Pager(
        first=first,
        last=first + len(page.items) - 1,
        previous_url=list_url(params, page=page.number - 1) if has_previous else None,
        next_url=list_url(params, page=page.number + 1) if has_next else None,
        first_page_url=list_url(params, page=None),
    )


@pages.get("/expenses")
def expenses() -> ResponseReturnValue:
    """List expenses with search, filters, sort and paging (FR-02, FR-05 to 07)."""
    params = list_parameters(request.args)
    context: dict[str, Any] = {
        "params": params,
        "categories": category_service().list_categories(),
        "filtered": any(name in params for name in FILTER_NAMES),
        "clear_url": url_for("pages.expenses"),
    }
    try:
        query = parse_list_query(params)
        results = expense_service().find_expenses(**query.filters)
    except ValidationError as error:
        # The form stays filled in, so the user can correct what they typed.
        html = render_template(
            "expenses/list.html", error=str(error), page=None, **context
        )
        return html, 400
    page = paginate(results, query.page)
    return render_template(
        "expenses/list.html",
        error=None,
        page=page,
        pager=pager(params, page),
        caption=SORT_CAPTIONS[(params["sort"], params["order"])],
        sort_links={field: sort_link(params, field) for field in ("date", "amount")},
        import_url=page_url("pages.import_export"),
        **context,
    )


def known_category(categories: Sequence[str]) -> Callable[[str], str]:
    """Return a parser that accepts only a listed category, ignoring case."""

    def parse(text: str) -> str:
        for name in categories:
            if name.casefold() == text.casefold():
                return name
        raise ValidationError("Choose a category from the list.")

    return parse


def describe(text: str) -> str:
    """Check the description, which must not be empty."""
    return require_text(text, "Description")


def parse_expense_form(
    values: Mapping[str, str], categories: Sequence[str]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Check each field; return the service arguments and any errors by field.

    Every field is checked, so the user sees all problems at once.
    """
    checks: tuple[tuple[str, str, str, Callable[[str], Any]], ...] = (
        ("date", "expense_date", "Enter a date.", parse_date),
        ("amount", "amount", "Enter an amount.", parse_amount),
        ("category", "category", "Choose a category.", known_category(categories)),
        ("description", "description", "Enter a description.", describe),
    )
    fields: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, argument, missing, parse in checks:
        text = values[name].strip()
        if not text:
            errors[name] = missing
            continue
        try:
            fields[argument] = parse(text)
        except ValidationError as error:
            errors[name] = str(error)
    return fields, errors


def submitted_values() -> dict[str, str]:
    """Return the four expense fields exactly as the form sent them."""
    return {name: request.form.get(name, "") for name in FORM_FIELDS}


def stored_values(expense: Expense) -> dict[str, str]:
    """Return an expense's fields as the text the form shows."""
    return {
        "date": expense.date.isoformat(),
        "amount": money(expense.amount),
        "category": expense.category,
        "description": expense.description,
    }


def render_form(
    *,
    heading: str,
    action: str,
    submit_label: str,
    values: Mapping[str, str],
    categories: Sequence[str],
    errors: Mapping[str, str] | None = None,
) -> ResponseReturnValue:
    """Render the add or edit form; a form with errors gets status 400."""
    errors = errors or {}
    page = render_template(
        "expenses/form.html",
        heading=heading,
        action=action,
        submit_label=submit_label,
        values=values,
        categories=categories,
        errors=errors,
        error_list=[(name, errors[name]) for name in FORM_FIELDS if name in errors],
        cancel_url=url_for("pages.expenses"),
    )
    return page, 400 if errors else 200


@pages.route("/expenses/new", methods=["GET", "POST"])
def new_expense() -> ResponseReturnValue:
    """Show the add form, or add the expense it sends (FR-01)."""
    categories = category_service().list_categories()
    form = {
        "heading": "Add expense",
        "action": url_for("pages.new_expense"),
        "submit_label": "Save expense",
        "categories": categories,
    }
    if request.method == "GET":
        blank = {"date": today().isoformat(), "amount": "", "category": ""}
        return render_form(values={**blank, "description": ""}, **form)
    values = submitted_values()
    fields, errors = parse_expense_form(values, categories)
    if errors:
        return render_form(values=values, errors=errors, **form)
    expense = expense_service().add_expense(**fields)
    flash(f"Expense {expense.id} added.", "success")
    return redirect(url_for("pages.expenses"))


@pages.route("/expenses/<expense_id>/edit", methods=["GET", "POST"])
def edit_expense(expense_id: str) -> ResponseReturnValue:
    """Show the edit form, or save the changes it sends (FR-03)."""
    service = expense_service()
    expense = service.get_expense(expense_id)
    categories = category_service().list_categories()
    form = {
        "heading": f"Edit {expense.id}",
        "action": url_for("pages.edit_expense", expense_id=expense.id),
        "submit_label": "Save changes",
        "categories": categories,
    }
    if request.method == "GET":
        return render_form(values=stored_values(expense), **form)
    values = submitted_values()
    fields, errors = parse_expense_form(values, categories)
    if errors:
        return render_form(values=values, errors=errors, **form)
    service.update_expense(expense.id, **fields)
    flash(f"Expense {expense.id} updated.", "success")
    return redirect(url_for("pages.expenses"))


@pages.route("/expenses/<expense_id>/delete", methods=["GET", "POST"])
def delete_expense(expense_id: str) -> ResponseReturnValue:
    """Ask for confirmation, and delete only when the form is sent (FR-03).

    GET only shows the expense, so following a link can never delete it.
    """
    service = expense_service()
    expense = service.get_expense(expense_id)
    if request.method == "GET":
        return render_template("expenses/delete.html", expense=expense)
    service.delete_expense(expense.id)
    flash(f"Expense {expense.id} deleted.", "success")
    return redirect(url_for("pages.expenses"))
