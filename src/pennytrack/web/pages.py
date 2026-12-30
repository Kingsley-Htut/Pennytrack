"""The pages of the web app: the dashboard (FR-18, FR-19), expenses (FR-01 to
FR-07), categories (FR-13), budgets (FR-14 to FR-18), reports (FR-08),
Import / Export (FR-10, FR-20) and settings (FR-21), as described in
docs/ui-design.md.

Routes stay thin: they read the query string or the form, call the services
directly (ADR 0005) and render a template. Pages that change data accept
POST only, need the CSRF token (Flask-WTF) and redirect afterwards, so
refreshing the next page never repeats the change.
"""

import contextlib
import datetime
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from pennytrack import __version__
from pennytrack.budgets import AlertLevel, BudgetChange, BudgetStatus, Month
from pennytrack.complete_export import complete_export, file_name
from pennytrack.csv_import import (
    MAX_IMPORT_BYTES,
    CsvImportError,
    ImportPlan,
    decode_import_bytes,
    plan_import,
)
from pennytrack.export import ExportError
from pennytrack.models import Expense
from pennytrack.queries import ExpenseQuestion, SpendingReport
from pennytrack.reporting import GroupTotal
from pennytrack.repository import ExpenseNotFoundError, LimitReachedError
from pennytrack.settings_service import CURRENCY_SYMBOL, parse_currency_symbol
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_plain_text,
)
from pennytrack.web.budget_bar import BudgetBar, budget_bar
from pennytrack.web.charts import (
    attention_finding,
    bars,
    category_finding,
    compared,
    comparison_finding,
    month_dates,
    month_span,
    monthly_totals,
    trend_finding,
    with_other,
)
from pennytrack.web.context import (
    budget_service,
    category_service,
    currency_symbol,
    expense_queries,
    expense_service,
    import_drafts,
    repository,
    settings_service,
    today,
    utc_now,
)
from pennytrack.web.edition import edition
from pennytrack.web.formatting import date_label, format_amount, month_label
from pennytrack.web.import_drafts import ImportDraft
from pennytrack.web.import_view import (
    ImportPreview,
    describe_preview,
    duplicate_numbers,
    file_label,
    import_message,
    same_as_preview,
)
from pennytrack.web.navigation import page_url
from pennytrack.web.paging import Page, find_page
from pennytrack.web.schemas import (
    money,
    parse_date_range,
    parse_flag,
    parse_list_query,
    parse_month,
    query_parameter,
    query_values,
)

pages = Blueprint("pages", __name__)


def amount_text(amount: Decimal) -> str:
    """Write an amount with the app's currency symbol, such as "$1,234.50"."""
    return format_amount(amount, currency_symbol())


# Templates write every amount through this filter, so each page shows the
# symbol from the settings (ADR 0018).
pages.add_app_template_filter(amount_text, "amount")

FILTER_NAMES = ("q", "start", "end", "category", "min", "max")
DEFAULT_ORDER = {"sort": "date", "order": "desc"}
SORT_CAPTIONS = {
    ("date", "desc"): "date, newest first",
    ("date", "asc"): "date, oldest first",
    ("amount", "desc"): "amount, highest first",
    ("amount", "asc"): "amount, lowest first",
}
FORM_FIELDS = ("date", "amount", "category", "description")

# One form field: its name, the service argument it becomes, the message when
# it is empty, and the function that parses it.
FieldCheck = tuple[str, str, str, Callable[[str], Any]]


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
        question = ExpenseQuestion(**query.filters)
    except ValidationError as error:
        # The form stays filled in, so the user can correct what they typed.
        html = render_template(
            "expenses/list.html", error=str(error), page=None, **context
        )
        return html, 400
    page = find_page(expense_queries(), question, query.page)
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
    clean = require_plain_text(text, "Description")
    edition().check_text("Description", clean)
    return clean


def check_form(
    values: Mapping[str, str], checks: Sequence[FieldCheck]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Check each field; return the service arguments and any errors by field.

    Every field is checked, so the user sees all problems at once.
    """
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


def parse_expense_form(
    values: Mapping[str, str], categories: Sequence[str]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Check the four expense fields; return the service arguments and errors."""
    return check_form(
        values,
        (
            ("date", "expense_date", "Enter a date.", parse_date),
            ("amount", "amount", "Enter an amount.", parse_amount),
            ("category", "category", "Choose a category.", known_category(categories)),
            ("description", "description", "Enter a description.", describe),
        ),
    )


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
    stamp: str | None = None,
    form_code: str | None = None,
    notice: str | None = None,
) -> ResponseReturnValue:
    """Render the add or edit form; a form with errors gets status 400.

    ``stamp`` and ``form_code`` are sent back with the form, in an edition that
    uses them. ``notice`` says why the form is shown again.
    """
    errors = errors or {}
    page = render_template(
        "expenses/form.html",
        stamp=stamp,
        form_code=form_code,
        notice=notice,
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
        return render_form(
            values={**blank, "description": ""},
            form_code=edition().new_form_code(),
            **form,
        )
    values = submitted_values()
    fields, errors = parse_expense_form(values, categories)
    code = request.form.get("form_code", "")
    if errors:
        # Nothing was added with this code, so the form keeps it.
        return render_form(values=values, errors=errors, form_code=code or None, **form)
    edition().use_form_code(repository(), code)
    expense = expense_service().add_expense(**fields)
    flash(f"Expense {expense.id} added.", "success")
    return redirect(url_for("pages.expenses"))


EXPENSE_GONE = (
    "This expense was deleted after you opened it, so your changes were not "
    "saved. What you typed is still here, and you can add it as a new expense."
)
FIELD_LABELS = {
    "date": "Date",
    "amount": "Amount",
    "category": "Category",
    "description": "Description",
}


@dataclass(frozen=True)
class ComparedField:
    """One field of an expense: what is saved now and what was typed."""

    name: str
    label: str
    saved: str
    typed: str
    different: bool


def compare_fields(expense: Expense, typed: Mapping[str, str]) -> list[ComparedField]:
    """Compare a stored expense with what somebody typed over an older one."""
    saved = stored_values(expense)
    compared = []
    for name, label in FIELD_LABELS.items():
        text = typed[name].strip()
        same = text == saved[name]
        if name == "amount":
            # "48" and "48.00" are the same amount.
            with contextlib.suppress(ValidationError):
                same = parse_amount(text) == expense.amount
        compared.append(ComparedField(name, label, saved[name], text, not same))
    return compared


def render_changed(expense: Expense, stamp: str | None) -> ResponseReturnValue:
    """Show what is saved now next to what was typed, and let the person choose."""
    page = render_template(
        "expenses/changed.html",
        expense=expense,
        fields=compare_fields(expense, submitted_values()),
        stamp=stamp,
    )
    return page, 409


def render_gone(categories: Sequence[str]) -> ResponseReturnValue:
    """Offer to add what was typed for an expense that no longer exists."""
    page, _ = render_form(
        heading="Add expense",
        action=url_for("pages.new_expense"),
        submit_label="Add it as a new expense",
        values=submitted_values(),
        categories=categories,
        form_code=edition().new_form_code(),
        notice=EXPENSE_GONE,
    )
    return page, 404


@pages.route("/expenses/<expense_id>/edit", methods=["GET", "POST"])
def edit_expense(expense_id: str) -> ResponseReturnValue:
    """Show the edit form, or save the changes it sends (FR-03).

    In an edition that looks for outdated pages, a form sends back the stamp
    of the expense it showed (FR-52).
    """
    service = expense_service()
    categories = category_service().list_categories()
    sent_stamp = request.form.get("stamp")
    try:
        expense = service.get_expense(expense_id)
    except ExpenseNotFoundError:
        if sent_stamp is None or not edition().checks_versions():
            raise
        return render_gone(categories)
    stamp = edition().expense_stamp(repository(), expense.id)
    form = {
        "heading": f"Edit {expense.id}",
        "action": url_for("pages.edit_expense", expense_id=expense.id),
        "submit_label": "Save changes",
        "categories": categories,
        "stamp": stamp,
    }
    if request.method == "GET":
        return render_form(values=stored_values(expense), **form)
    if stamp is not None and sent_stamp != stamp:
        return render_changed(expense, stamp)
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

    GET only shows the expense, so following a link can never delete it. An
    expense that changed since then is shown again instead of deleted, in an
    edition that looks for outdated pages (FR-52).
    """
    service = expense_service()
    expense = service.get_expense(expense_id)
    stamp = edition().expense_stamp(repository(), expense.id)
    if request.method == "GET":
        return render_template(
            "expenses/delete.html", expense=expense, stamp=stamp, changed=False
        )
    if stamp is not None and request.form.get("stamp") != stamp:
        page = render_template(
            "expenses/delete.html", expense=expense, stamp=stamp, changed=True
        )
        return page, 409
    service.delete_expense(expense.id)
    flash(f"Expense {expense.id} deleted.", "success")
    return redirect(url_for("pages.expenses"))


# Categories ------------------------------------------------------------------

CATEGORY_HINT = (
    "A new name, such as Pets or Gifts. A name already in the list is refused, "
    "even with different capital letters."
)


def render_categories(
    values: Mapping[str, str] | None = None, error: str | None = None
) -> ResponseReturnValue:
    """Render the Categories page; a form with an error gets status 400."""
    page = render_template(
        "categories.html",
        rows=category_service().category_usage(),
        values=values or {"name": ""},
        error=error,
        error_list=[("name", error)] if error else [],
        hint=CATEGORY_HINT,
    )
    return page, 400 if error else 200


@pages.route("/categories", methods=["GET", "POST"])
def categories() -> ResponseReturnValue:
    """List every category, and add the custom one the form sends (FR-13)."""
    if request.method == "GET":
        return render_categories()
    values = {"name": request.form.get("name", "")}
    fields, errors = check_form(
        values, (("name", "name", "Enter a category name.", str),)
    )
    if errors:
        return render_categories(values, errors["name"])
    try:
        name = category_service().add_category(fields["name"])
    except ValidationError as error:
        # For example, the name is already listed, perhaps with other capitals.
        return render_categories(values, str(error))
    flash(f"The category {name} was added.", "success")
    return redirect(url_for("pages.categories"))


# Budgets -------------------------------------------------------------------

OVERALL = "overall"
CATEGORY_PREFIX = "category:"
BUDGET_FIELDS = ("budget", "amount", "month")
# The shape and colour family for each level (ui-design 6.6). The word itself
# is the level's own value, so the meaning never depends on the colour.
STATUS_STYLES = {
    AlertLevel.OK: ("tick", "ok"),
    AlertLevel.APPROACHING: ("warning", "approaching"),
    AlertLevel.EXCEEDED: ("cross", "exceeded"),
}


@dataclass(frozen=True)
class BudgetCard:
    """One budget in the chosen month, as the Budgets page shows it."""

    title: str
    short_name: str
    word: str
    shape: str
    tone: str
    bar: BudgetBar
    label: str
    edit_url: str
    stop_url: str


@dataclass(frozen=True)
class ChangeRow:
    """One stored budget change, as text for the history table."""

    month: str
    budget: str
    amount: str


def budget_key(category: str | None) -> str:
    """Return the form value that names a budget.

    The prefix keeps a category called "overall" apart from the overall budget.
    """
    return OVERALL if category is None else CATEGORY_PREFIX + category


def budget_title(category: str | None) -> str:
    """Return a budget's heading."""
    return "Overall monthly budget" if category is None else category


def budget_short_name(category: str | None) -> str:
    """Return a budget's name for links and messages, such as "Food budget"."""
    return "overall budget" if category is None else f"{category} budget"


def budget_label(status: BudgetStatus) -> str:
    """Describe the spending, such as "$412.50 of $500.00 (82%), $87.50 left"."""
    word = "left" if status.remaining >= 0 else "over"
    return (
        f"{amount_text(status.spent)} of {amount_text(status.amount)} "
        f"({status.percent_used}%), {amount_text(abs(status.remaining))} {word}"
    )


def budget_card(status: BudgetStatus, month: Month) -> BudgetCard:
    """Prepare one budget's card, with links to change or stop it."""
    shape, tone = STATUS_STYLES[status.level]
    key = budget_key(status.category)
    return BudgetCard(
        title=budget_title(status.category),
        short_name=budget_short_name(status.category),
        word=status.level.value,
        shape=shape,
        tone=tone,
        bar=budget_bar(status),
        label=budget_label(status),
        edit_url=url_for("pages.set_budget", budget=key, month=str(month)),
        stop_url=url_for("pages.stop_budget", budget=key, month=str(month)),
    )


def change_row(change: BudgetChange) -> ChangeRow:
    """Describe one stored budget change for the history table."""
    amount = "Stopped" if change.amount is None else amount_text(change.amount)
    return ChangeRow(
        month=month_label(change.effective_from),
        budget=budget_title(change.category),
        amount=amount,
    )


def month_link(month: Month, step: int) -> str | None:
    """Link to the month ``step`` months away, or None past year 1 or 9999."""
    try:
        target = month.plus(step)
    except ValidationError:
        return None
    return url_for("pages.budgets", month=str(target))


@pages.get("/budgets")
def budgets() -> ResponseReturnValue:
    """Show every budget's status in a month, by default this month (FR-18)."""
    service = budget_service()
    current = Month.of(today())
    context: dict[str, Any] = {
        "history": [change_row(change) for change in service.list_changes()],
        "this_month_url": url_for("pages.budgets"),
    }
    try:
        month = parse_month(request.args, today())
    except ValidationError as error:
        # The month field keeps what was typed, so it can be corrected.
        html = render_template(
            "budgets/list.html",
            error=str(error),
            month_value=request.args.get("month", ""),
            add_url=url_for("pages.set_budget"),
            **context,
        )
        return html, 400
    statuses = service.statuses(month)
    return render_template(
        "budgets/list.html",
        error=None,
        month_value=str(month),
        month_label=month_label(month),
        is_current=month == current,
        previous_url=month_link(month, -1),
        next_url=month_link(month, 1),
        overall=next(
            (budget_card(s, month) for s in statuses if s.category is None), None
        ),
        category_cards=[
            budget_card(s, month) for s in statuses if s.category is not None
        ],
        add_url=url_for("pages.set_budget", month=str(month)),
        **context,
    )


def budget_categories(
    categories: Sequence[str], changes: Iterable[BudgetChange]
) -> list[str]:
    """Return the categories a budget can name, sorted ignoring case.

    These are the listed categories plus any that already have a budget, so
    a budget set through the API can still be changed or stopped here.
    """
    names = {name.casefold(): name for name in categories}
    for change in changes:
        if change.category is not None:
            names.setdefault(change.category.casefold(), change.category)
    return sorted(names.values(), key=str.casefold)


def budget_choice(categories: Sequence[str]) -> Callable[[str], str | None]:
    """Return a parser for the Budget field: None is the overall budget."""
    category = known_category(categories)

    def parse(text: str) -> str | None:
        if text == OVERALL:
            return None
        if not text.startswith(CATEGORY_PREFIX):
            raise ValidationError("Choose a budget from the list.")
        return category(text.removeprefix(CATEGORY_PREFIX))

    return parse


def budget_checks(categories: Sequence[str], *, stop: bool) -> list[FieldCheck]:
    """Return the checks for the set form, or for the stop form without amount."""
    checks: list[FieldCheck] = [
        ("budget", "category", "Choose a budget.", budget_choice(categories)),
        ("amount", "amount", "Enter an amount.", parse_amount),
        ("month", "effective_from", "Enter a month.", Month.parse),
    ]
    return [check for check in checks if not (stop and check[0] == "amount")]


def budgets_url(month_text: str) -> str:
    """Link back to the Budgets page, at the given month when it is valid."""
    try:
        month = Month.parse(month_text)
    except ValidationError:
        return url_for("pages.budgets")
    return url_for("pages.budgets", month=str(month))


def opening_values(categories: Sequence[str], *, stop: bool) -> dict[str, str]:
    """Return the form's first values, filled in from the link that opened it.

    An Edit link names a budget and a month; the set form then also shows
    the amount that budget has in that month.
    """
    month_text = request.args.get("month", "").strip() or str(Month.of(today()))
    values = {
        "budget": request.args.get("budget", ""),
        "amount": "",
        "month": month_text,
    }
    try:
        category = budget_choice(categories)(values["budget"])
        month = Month.parse(month_text)
    except ValidationError:
        return values
    values["budget"] = budget_key(category)
    if not stop:
        wanted = values["budget"].casefold()
        for status in budget_service().statuses(month):
            if budget_key(status.category).casefold() == wanted:
                values["amount"] = money(status.amount)
    return values


def render_budget_form(
    *,
    stop: bool,
    values: Mapping[str, str],
    categories: Sequence[str],
    errors: Mapping[str, str] | None = None,
) -> ResponseReturnValue:
    """Render the set or stop form; a form with errors gets status 400."""
    errors = errors or {}
    names = ("budget", "month") if stop else BUDGET_FIELDS
    page = render_template(
        "budgets/form.html",
        stop=stop,
        heading="Stop a budget" if stop else "Set a budget",
        action=url_for("pages.stop_budget" if stop else "pages.set_budget"),
        submit_label="Stop budget" if stop else "Save budget",
        overall_option=(budget_key(None), "Overall monthly budget (all spending)"),
        category_options=[(budget_key(name), name) for name in categories],
        values=values,
        errors=errors,
        error_list=[(name, errors[name]) for name in names if name in errors],
        cancel_url=budgets_url(values["month"]),
    )
    return page, 400 if errors else 200


def submitted_budget() -> dict[str, str]:
    """Return the budget form's fields exactly as the form sent them."""
    return {name: request.form.get(name, "") for name in BUDGET_FIELDS}


@pages.route("/budgets/set", methods=["GET", "POST"])
def set_budget() -> ResponseReturnValue:
    """Show the budget form, or set the budget it sends (FR-14 to FR-16)."""
    service = budget_service()
    categories = budget_categories(
        category_service().list_categories(), service.list_changes()
    )
    if request.method == "GET":
        values = opening_values(categories, stop=False)
        return render_budget_form(stop=False, values=values, categories=categories)
    values = submitted_budget()
    fields, errors = check_form(values, budget_checks(categories, stop=False))
    if errors:
        return render_budget_form(
            stop=False, values=values, categories=categories, errors=errors
        )
    change = service.set_budget(**fields)
    flash(
        f"The {budget_short_name(change.category)} is set to "
        f"{amount_text(fields['amount'])} from "
        f"{month_label(change.effective_from)}.",
        "success",
    )
    return redirect(url_for("pages.budgets", month=str(change.effective_from)))


@pages.route("/budgets/stop", methods=["GET", "POST"])
def stop_budget() -> ResponseReturnValue:
    """Ask which month to stop a budget from; stop it when the form is sent.

    GET only shows the form, so following a link never stops a budget.
    """
    service = budget_service()
    categories = budget_categories(
        category_service().list_categories(), service.list_changes()
    )
    if request.method == "GET":
        values = opening_values(categories, stop=True)
        return render_budget_form(stop=True, values=values, categories=categories)
    values = submitted_budget()
    fields, errors = check_form(values, budget_checks(categories, stop=True))
    if not errors:
        try:
            change = service.stop_budget(**fields)
        except ValidationError as error:
            # For example, no such budget is running in that month.
            errors = {"month": str(error)}
    if errors:
        return render_budget_form(
            stop=True, values=values, categories=categories, errors=errors
        )
    flash(
        f"The {budget_short_name(change.category)} is stopped from "
        f"{month_label(change.effective_from)}.",
        "success",
    )
    return redirect(url_for("pages.budgets", month=str(change.effective_from)))


# Dashboard -------------------------------------------------------------------

DASHBOARD_FIELDS = ("month", "compare", "from", "to")


@dataclass(frozen=True)
class DashboardMonths:
    """The months the dashboard shows, from its form or the defaults."""

    month: Month
    compare: Month
    first: Month
    last: Month


def earlier(month: Month, months: int) -> Month:
    """Return the month ``months`` before, stopping at January of year 1."""
    try:
        return month.plus(-months)
    except ValidationError:
        return Month(1, 1)


def dashboard_months(args: Mapping[str, str], current: Month) -> DashboardMonths:
    """Read the dashboard's form; every field is optional.

    The defaults are this month, compared with the month before, and spending
    over the 12 months that end with the chosen month.
    """
    given = query_values(args, DASHBOARD_FIELDS)

    def read(name: str, default: Month) -> Month:
        if name not in given:
            return default
        return query_parameter(name, Month.parse, given[name])

    month = read("month", current)
    compare = read("compare", earlier(month, 1))
    last = read("to", month)
    first = read("from", earlier(last, 11))
    return DashboardMonths(month, compare, first, last)


def spending_between(first: Month, last: Month) -> SpendingReport:
    """Return the figures from the start of ``first`` to the end of ``last``."""
    return expense_queries().report(first.first_day, last.last_day)


def dashboard_context(months: DashboardMonths, span: Sequence[Month]) -> dict[str, Any]:
    """Gather everything the dashboard shows for valid months."""
    in_month = spending_between(months.month, months.month)
    in_compare = spending_between(months.compare, months.compare)
    summary = in_month.summary
    compare_spent = in_compare.summary.total
    categories = in_month.categories
    compare_categories = in_compare.categories
    trend = monthly_totals(spending_between(months.first, months.last).months, span)
    statuses = budget_service().statuses(months.month)
    cards = [budget_card(status, months.month) for status in statuses]
    symbol = currency_symbol()
    return {
        "form": {
            "month": str(months.month),
            "compare": str(months.compare),
            "from": str(months.first),
            "to": str(months.last),
        },
        "month_label": month_label(months.month),
        "compare_label": month_label(months.compare),
        "summary": summary,
        "overall": next(
            (
                card
                for s, card in zip(statuses, cards, strict=True)
                if s.category is None
            ),
            None,
        ),
        "budget_cards": cards,
        "attention": [
            card
            for s, card in zip(statuses, cards, strict=True)
            if s.level is not AlertLevel.OK
        ],
        "attention_text": attention_finding(
            [status.level for status in statuses], months.month
        ),
        "category_bars": bars(with_other(categories)),
        "category_rows": categories,
        "category_text": category_finding(
            categories, summary.total, months.month, symbol
        ),
        "trend_bars": bars(trend),
        "trend_rows": trend,
        "trend_text": trend_finding(trend, symbol),
        "has_trend": any(group.count for group in trend),
        "compare_bars": compared(categories, compare_categories),
        "compare_rows": compared(categories, compare_categories, limit=None),
        "compare_spent": compare_spent,
        "compare_change": summary.total - compare_spent,
        "compare_text": comparison_finding(
            months.month, summary.total, months.compare, compare_spent, symbol
        ),
        "budgets_url": url_for("pages.budgets", month=str(months.month)),
        "set_overall_url": url_for(
            "pages.set_budget", budget=budget_key(None), month=str(months.month)
        ),
    }


@pages.get("/")
def dashboard() -> ResponseReturnValue:
    """Show how a month is going: figures, alerts and four charts (FR-18, FR-19).

    An edition may send a new user to another page first, as the Mac app does
    with its welcome page (FR-31).
    """
    start_page = edition().start_page()
    if start_page is not None:
        return redirect(start_page, code=303)
    try:
        months = dashboard_months(request.args, Month.of(today()))
        span = month_span(months.first, months.last)
    except ValidationError as error:
        # The form keeps what was typed, so it can be corrected.
        form = {name: request.args.get(name, "") for name in DASHBOARD_FIELDS}
        html = render_template(
            "dashboard.html",
            error=str(error),
            form=form,
            warnings=edition().dashboard_warnings(),
        )
        return html, 400
    return render_template(
        "dashboard.html",
        error=None,
        warnings=edition().dashboard_warnings(),
        **dashboard_context(months, span),
    )


# Reports ---------------------------------------------------------------------

REPORT_FIELDS = ("start", "end")


@dataclass(frozen=True)
class QuickRange:
    """A one-click date range above the report form."""

    label: str
    url: str
    current: bool


def quick_ranges(given: Mapping[str, str], day: datetime.date) -> list[QuickRange]:
    """Return links for this month, this year and all expenses.

    A link is marked current when the form holds exactly its range.
    """
    month_start, month_end = month_dates(Month.of(day))
    ranges = (
        (
            "This month",
            {"start": month_start.isoformat(), "end": month_end.isoformat()},
        ),
        (
            "This year",
            {"start": f"{day.year:04d}-01-01", "end": f"{day.year:04d}-12-31"},
        ),
        ("All expenses", {}),
    )
    chosen = {name: value for name, value in given.items() if value}
    return [
        QuickRange(label, url_for("pages.reports", **params), params == chosen)
        for label, params in ranges
    ]


def report_title(start: datetime.date | None, end: datetime.date | None) -> str:
    """Describe the range a report covers, such as "From 1 December 2026"."""
    if start is not None and end is not None:
        return f"{date_label(start)} to {date_label(end)}"
    if start is not None:
        return f"From {date_label(start)}"
    if end is not None:
        return f"Up to {date_label(end)}"
    return "All expenses"


def named_months(groups: Sequence[GroupTotal]) -> list[GroupTotal]:
    """Relabel monthly totals from "2026-12" to "December 2026"."""
    return [
        GroupTotal(month_label(Month.parse(group.label)), group.count, group.total)
        for group in groups
    ]


@pages.get("/reports")
def reports() -> ResponseReturnValue:
    """Show totals, category totals and monthly totals for a date range (FR-08)."""
    form = {name: request.args.get(name, "").strip() for name in REPORT_FIELDS}
    ranges = quick_ranges(form, today())
    try:
        dates = parse_date_range(request.args)
        report = expense_queries().report(**dates)
    except ValidationError as error:
        # The form keeps what was typed, so it can be corrected.
        html = render_template(
            "reports.html", error=str(error), form=form, ranges=ranges
        )
        return html, 400
    return render_template(
        "reports.html",
        error=None,
        form=form,
        ranges=ranges,
        title=report_title(dates.get("start"), dates.get("end")),
        summary=report.summary,
        categories=report.categories,
        months=named_months(report.months),
        export_url=url_for(
            "api.export_csv", **{name: value for name, value in form.items() if value}
        ),
    )


# Import / Export -------------------------------------------------------------

EXPORT_FIELDS = ("start", "end")
IMPORT_FILE_HINT = (
    f"UTF-8, at most {MAX_IMPORT_BYTES // (1024 * 1024)} MiB. Columns: date "
    "(YYYY-MM-DD), amount (such as 12.50, with no currency sign), category and "
    "description. A file exported by PennyTrack can be imported as it is."
)
CHOOSE_FILE = "Choose a CSV file to preview."
NO_ROWS = "The file has a header but no rows to import."
EXPENSES_CHANGED = (
    "Your expenses changed after the preview, so nothing was imported. Check "
    "this new preview, then choose again."
)
NOTHING_TO_IMPORT = "There is nothing to import from this file, so nothing changed."


def render_import_export(**context: Any) -> str:
    """Render the Import / Export page; ``context`` replaces any default part."""
    values: dict[str, Any] = {
        "export_form": {"start": "", "end": ""},
        "export_error": None,
        "file_error": None,
        # What is wrong in an edition's own section: a field's id and the message.
        "more_errors": [],
        "file_hint": IMPORT_FILE_HINT,
        "notice": None,
        "preview": None,
        "expense_count": expense_queries().count(),
        "everything_error": None,
        "everything_adds": edition().everything_adds,
        "import_promise": edition().import_promise,
        "extra_section": edition().import_template,
        **edition().import_context(),
    }
    values.update(context)
    return render_template("import_export.html", **values)


def store_preview(plan: ImportPlan, text: str, file_name: str) -> ImportPreview:
    """Keep a file without row errors as a one-time draft and describe it."""
    code = None
    if not plan.errors:
        draft = ImportDraft(
            text, file_name, len(plan.new_rows), duplicate_numbers(plan)
        )
        code = import_drafts().store(draft)
    return describe_preview(plan, file_name, code)


@pages.get("/import-export")
def import_export() -> ResponseReturnValue:
    """Show the export form and the import form (FR-10, FR-20)."""
    return render_import_export()


@pages.get("/import-export/export")
def export_expenses() -> ResponseReturnValue:
    """Export all expenses, or those in a date range, as CSV (FR-10, FR-33).

    The edition decides how the person gets the file: as a download, or in the
    Mac app through the Mac's save dialog.
    """
    form = {name: request.args.get(name, "").strip() for name in EXPORT_FIELDS}
    try:
        limits = parse_date_range(request.args)
        edition().begin_export()
        expenses = expense_service().find_expenses(**limits)
    except ValidationError as error:
        # The form keeps what was typed, so it can be corrected.
        return render_import_export(export_form=form, export_error=str(error)), 400
    try:
        return edition().send_export(expenses)
    except ExportError as error:
        message = f"{error} Nothing was saved."
        return render_import_export(export_form=form, export_error=message), 500


@pages.get("/import-export/everything")
def export_everything() -> ResponseReturnValue:
    """Give the person one file with everything PennyTrack keeps (FR-54)."""
    edition().begin_export()
    content = complete_export(
        expense_service().list_expenses(),
        budget_service().list_changes(),
        repository().list_custom_categories(),
        {CURRENCY_SYMBOL: currency_symbol()},
        version=__version__,
        made_at=utc_now(),
        part=edition().complete_export_part(),
    )
    try:
        return edition().send_everything(content, file_name(today()))
    except ExportError as error:
        message = f"{error} Nothing was saved."
        return render_import_export(everything_error=message), 500


@pages.post("/import-export/preview")
def preview_import() -> ResponseReturnValue:
    """Check an uploaded CSV file and show what importing it would do (FR-20).

    Nothing is saved. A file without row errors is kept as a one-time draft,
    so the Import buttons send exactly the file that was shown (ADR 0017).
    """
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return render_import_export(file_error=CHOOSE_FILE), 400
    try:
        # Read one byte past the limit so that a file that is too large is noticed.
        text = decode_import_bytes(upload.stream.read(MAX_IMPORT_BYTES + 1))
        edition().begin_file()
        stored = expense_service().list_expenses()
        plan = plan_import(text, stored, edition().check_text)
        if not plan.errors:
            edition().check_room(repository(), len(plan.new_rows))
    except CsvImportError as error:
        return render_import_export(file_error=str(error)), 400
    except LimitReachedError as error:
        status = 409 if error.seconds is None else 429
        return render_import_export(file_error=str(error)), status
    if not plan.row_count:
        return render_import_export(file_error=NO_ROWS), 400
    preview = store_preview(plan, text, file_label(upload.filename))
    return render_import_export(preview=preview)


@pages.post("/import-export/import")
def import_expenses() -> ResponseReturnValue:
    """Import a previewed file: every row or none (FR-20).

    The file comes from the preview's one-time draft and is checked again
    against the expenses stored now. If the result differs from what the
    preview showed, nothing is imported and a new preview is shown instead.
    """
    include = parse_flag(
        request.form.get("include_duplicates", "false"), "include_duplicates"
    )
    draft = import_drafts().take(request.form.get("draft", ""))
    if draft is None:
        return render_import_export(notice=edition().preview_gone_message), 400
    edition().begin_import(repository())
    stored = expense_service().list_expenses()
    plan = plan_import(draft.text, stored, edition().check_text)
    if not same_as_preview(draft, plan):
        preview = store_preview(plan, draft.text, draft.file_name)
        return render_import_export(notice=EXPENSES_CHANGED, preview=preview), 409
    result = edition().import_expenses(repository(), plan, include_duplicates=include)
    if not result.imported:
        return render_import_export(notice=NOTHING_TO_IMPORT), 400
    flash(import_message(result, len(plan.duplicate_rows), include), "success")
    return redirect(url_for("pages.expenses"))


# Settings ----------------------------------------------------------------------

SYMBOL_HINT = (
    "Shown before every amount on these pages, for example $, \u20ac, \u00a3 or "
    "AUD. 1 to 5 characters, with no digits or spaces."
)
EXAMPLE_AMOUNT = Decimal("1234.50")


def render_settings(
    values: Mapping[str, str] | None = None, error: str | None = None
) -> ResponseReturnValue:
    """Render the Settings page; a form with an error gets status 400."""
    symbol = currency_symbol()
    page = render_template(
        "settings.html",
        values=values or {"currency_symbol": symbol},
        example=format_amount(EXAMPLE_AMOUNT, symbol),
        error=error,
        error_list=[("currency_symbol", error)] if error else [],
        hint=SYMBOL_HINT,
        version=__version__,
        plain_number_places=edition().plain_number_places,
        extra_sections=edition().settings_template,
        **edition().settings_context(),
    )
    return page, 400 if error else 200


@pages.route("/settings", methods=["GET", "POST"])
def settings() -> ResponseReturnValue:
    """Show the settings, and change the currency symbol the form sends (FR-21).

    The hosted edition has a page of its own, with a time zone (FR-51).
    """
    own_page = edition().settings_page()
    if own_page is not None:
        return own_page
    if request.method == "GET":
        return render_settings()
    values = {"currency_symbol": request.form.get("currency_symbol", "")}
    fields, errors = check_form(
        values,
        (
            (
                "currency_symbol",
                "symbol",
                "Enter a currency symbol.",
                parse_currency_symbol,
            ),
        ),
    )
    if errors:
        return render_settings(values, errors["currency_symbol"])
    symbol = settings_service().set_currency_symbol(fields["symbol"])
    example = format_amount(EXAMPLE_AMOUNT, symbol)
    flash(f"Amounts are now shown with {symbol}, for example {example}.", "success")
    return redirect(url_for("pages.settings"))
