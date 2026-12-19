"""Translate between JSON and PennyTrack's own types (FR-22, ADR 0014, 0015).

Amounts travel as strings such as "12.50", dates as "YYYY-MM-DD" and months as
"YYYY-MM". Every check reuses pennytrack.validation or the budget models, so
the API follows the same rules as the menu. Nothing here decides business
rules.
"""

import datetime
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pennytrack.budgets import BudgetChange, BudgetStatus, Month
from pennytrack.csv_import import ImportPlan
from pennytrack.models import Expense, NewExpense
from pennytrack.reporting import GroupTotal, Summary
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_plain_text,
)

EXPENSE_FIELDS = ("date", "amount", "category", "description")
LIST_PARAMETERS = (
    "q",
    "start",
    "end",
    "category",
    "min",
    "max",
    "sort",
    "order",
    "page",
)
ORDERS = ("asc", "desc")
FLAGS = ("true", "false")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class ListQuery:
    """A parsed expense list request: arguments for find_expenses and a page."""

    filters: dict[str, Any]
    page: int


def money(amount: Decimal) -> str:
    """Return an amount as exact text with two decimal places, such as "12.50"."""
    return str(amount.quantize(_CENT))


def optional_money(amount: Decimal | None) -> str | None:
    """Like money(), but None stays None."""
    return None if amount is None else money(amount)


def _expense_fields(expense: Expense | NewExpense) -> dict[str, str]:
    return {
        "date": expense.date.isoformat(),
        "amount": money(expense.amount),
        "category": expense.category,
        "description": expense.description,
    }


def expense_to_json(expense: Expense) -> dict[str, str]:
    """Return an expense as JSON-ready text, with the amount as a string."""
    return {"id": expense.id, **_expense_fields(expense)}


def summary_to_json(summary: Summary) -> dict[str, Any]:
    """Return report headline figures; empty sets have null averages."""
    return {
        "count": summary.count,
        "total": money(summary.total),
        "average": optional_money(summary.average),
        "minimum": optional_money(summary.minimum),
        "maximum": optional_money(summary.maximum),
    }


def groups_to_json(groups: Sequence[GroupTotal], label: str) -> list[dict[str, Any]]:
    """Return group totals, naming each group's label ``label``."""
    return [
        {label: group.label, "count": group.count, "total": money(group.total)}
        for group in groups
    ]


def budget_status_to_json(status: BudgetStatus) -> dict[str, Any]:
    """Return one budget's status. A null category is the overall budget."""
    return {
        "category": status.category,
        "amount": money(status.amount),
        "spent": money(status.spent),
        "remaining": money(status.remaining),
        "percent_used": status.percent_used,
        "status": status.level.value,
    }


def budget_change_to_json(change: BudgetChange) -> dict[str, Any]:
    """Return one budget change. A null amount means the budget stops."""
    return {
        "category": change.category,
        "effective_from": str(change.effective_from),
        "amount": optional_money(change.amount),
    }


def import_plan_to_json(plan: ImportPlan) -> dict[str, Any]:
    """Return what an import would do, listing every valid and invalid row."""
    return {
        "rows_read": plan.row_count,
        "new": len(plan.new_rows),
        "duplicates": len(plan.duplicate_rows),
        "can_import": not plan.errors,
        "errors": [
            {"row": error.row_number, "message": error.message} for error in plan.errors
        ],
        "rows": [
            {
                "row": row.row_number,
                **_expense_fields(row.expense),
                "duplicate_of": row.duplicate_of,
            }
            for row in plan.rows
        ],
    }


def json_object(data: Any) -> dict[str, Any]:
    """Check that a request body is a JSON object and return it."""
    if not isinstance(data, dict):
        raise ValidationError(
            "The request body must be a JSON object, sent with "
            "Content-Type: application/json."
        )
    return data


def check_fields(
    data: Mapping[str, Any],
    allowed: Sequence[str],
    required: Sequence[str] = (),
    nullable: Sequence[str] = (),
) -> None:
    """Refuse unknown, missing and null fields, naming each one.

    Fields listed in ``nullable`` may be null on purpose.
    """
    unknown = sorted(name for name in data if name not in allowed)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(unknown)}.")
    missing = [name for name in required if name not in data]
    if missing:
        raise ValidationError(f"Missing fields: {', '.join(missing)}.")
    null = [
        name
        for name in allowed
        if name in data and data[name] is None and name not in nullable
    ]
    if null:
        raise ValidationError(f"These fields cannot be null: {', '.join(null)}.")


def parse_expense_fields(data: Mapping[str, Any], *, partial: bool) -> dict[str, Any]:
    """Turn a JSON expense into keyword arguments for ExpenseService.

    With ``partial`` (for PATCH) every field is optional; otherwise all four
    are required.
    """
    check_fields(data, EXPENSE_FIELDS, () if partial else EXPENSE_FIELDS)
    values: dict[str, Any] = {}
    if "date" in data:
        values["expense_date"] = parse_date(data["date"])
    if "amount" in data:
        values["amount"] = parse_amount(data["amount"])
    for name in ("category", "description"):
        if name in data:
            values[name] = require_plain_text(data[name], name.capitalize())
    return values


def parse_budget_fields(
    data: Mapping[str, Any], today: datetime.date, *, stop: bool
) -> dict[str, Any]:
    """Turn a JSON budget change into keyword arguments for BudgetService.

    ``category`` is required and null means the overall budget, so leaving it
    out by mistake can never change the overall budget. ``effective_from``
    defaults to the current month (FR-16).
    """
    if stop:
        check_fields(data, ("category", "effective_from"), ("category",), ("category",))
    else:
        check_fields(
            data,
            ("category", "amount", "effective_from"),
            ("category", "amount"),
            ("category",),
        )
    category = data["category"]
    if category is not None:
        category = require_plain_text(category, "Category")
    values: dict[str, Any] = {"category": category}
    if not stop:
        values["amount"] = parse_amount(data["amount"])
    if "effective_from" in data:
        values["effective_from"] = Month.parse(data["effective_from"])
    else:
        values["effective_from"] = Month.of(today)
    return values


def query_values(args: Mapping[str, str], allowed: Sequence[str]) -> dict[str, str]:
    """Return the non-empty query parameters, refusing unknown names."""
    unknown = sorted(name for name in args if name not in allowed)
    if unknown:
        raise ValidationError(f"Unknown query parameters: {', '.join(unknown)}.")
    return {name: value.strip() for name, value in args.items() if value.strip()}


def query_parameter(name: str, parse: Callable[[str], Any], text: str) -> Any:
    """Parse one query parameter, saying which one was wrong if it fails."""
    try:
        return parse(text)
    except ValidationError as exc:
        raise ValidationError(f"Query parameter '{name}': {exc}") from None


def parse_list_query(args: Mapping[str, str]) -> ListQuery:
    """Read the expense list's query string. Empty values count as absent."""
    given = query_values(args, LIST_PARAMETERS)
    filters: dict[str, Any] = {}
    if "q" in given:
        filters["text"] = given["q"]
    if "category" in given:
        filters["category"] = given["category"]
    filters.update(_dates(given))
    if "min" in given:
        filters["min_amount"] = query_parameter("min", parse_amount, given["min"])
    if "max" in given:
        filters["max_amount"] = query_parameter("max", parse_amount, given["max"])
    if "sort" in given:
        filters["sort_by"] = given["sort"]
    order = given.get("order", "asc")
    if order not in ORDERS:
        raise ValidationError("Query parameter 'order' must be asc or desc.")
    filters["descending"] = order == "desc"
    return ListQuery(filters=filters, page=_page_number(given.get("page", "1")))


def parse_date_range(args: Mapping[str, str]) -> dict[str, datetime.date]:
    """Read optional ``start`` and ``end`` dates, as keyword arguments."""
    return _dates(query_values(args, ("start", "end")))


def parse_month(args: Mapping[str, str], today: datetime.date) -> Month:
    """Read an optional ``month`` (YYYY-MM); the default is the current month."""
    given = query_values(args, ("month",))
    if "month" in given:
        return query_parameter("month", Month.parse, given["month"])
    return Month.of(today)


def parse_flag(text: str, name: str) -> bool:
    """Read a true or false form value."""
    value = text.strip().casefold()
    if value not in FLAGS:
        raise ValidationError(f"Field '{name}' must be true or false.")
    return value == "true"


def _dates(given: Mapping[str, str]) -> dict[str, datetime.date]:
    return {
        name: query_parameter(name, parse_date, given[name])
        for name in ("start", "end")
        if name in given
    }


def _page_number(text: str) -> int:
    # isascii() stops digits such as "²", which isdigit() accepts but int()
    # cannot read.
    if not (text.isascii() and text.isdigit()) or int(text) < 1:
        raise ValidationError(
            "Query parameter 'page' must be a whole number of 1 or more."
        )
    return int(text)
