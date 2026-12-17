"""The pages of the web app: expenses (FR-01 to FR-07) and budgets (FR-14 to
FR-18), as described in docs/ui-design.md.

Routes stay thin: they read the query string or the form, call the services
directly (ADR 0005) and render a template. Pages that change data accept
POST only, need the CSRF token (Flask-WTF) and redirect afterwards, so
refreshing the next page never repeats the change.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from pennytrack.budgets import AlertLevel, BudgetChange, BudgetStatus, Month
from pennytrack.models import Expense
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_text,
)
from pennytrack.web.budget_bar import BudgetBar, budget_bar
from pennytrack.web.context import (
    budget_service,
    category_service,
    expense_service,
    today,
)
from pennytrack.web.navigation import page_url
from pennytrack.web.paging import Page, paginate
from pennytrack.web.schemas import money, parse_list_query, parse_month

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


# Budgets -------------------------------------------------------------------

OVERALL = "overall"
CATEGORY_PREFIX = "category:"
BUDGET_FIELDS = ("budget", "amount", "month")
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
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


def month_label(month: Month) -> str:
    """Return a month as words, such as "December 2026"."""
    return f"{MONTH_NAMES[month.month - 1]} {month.year}"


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
    """Describe the spending, such as "412.50 of 500.00 (82%), 87.50 left"."""
    word = "left" if status.remaining >= 0 else "over"
    return (
        f"{format_amount(status.spent)} of {format_amount(status.amount)} "
        f"({status.percent_used}%), {format_amount(abs(status.remaining))} {word}"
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
    amount = "Stopped" if change.amount is None else format_amount(change.amount)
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
        f"{format_amount(fields['amount'])} from "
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
