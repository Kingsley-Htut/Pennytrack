"""Translate between JSON and PennyTrack's own types (FR-22, ADR 0014).

Amounts travel as strings such as "12.50" and dates as "YYYY-MM-DD". Every
check reuses pennytrack.validation, so the API follows the same rules as the
menu. Nothing here decides business rules.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pennytrack.models import Expense
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_text,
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
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class ListQuery:
    """A parsed expense list request: arguments for find_expenses and a page."""

    filters: dict[str, Any]
    page: int


def expense_to_json(expense: Expense) -> dict[str, str]:
    """Return an expense as JSON-ready text, with the amount as a string."""
    return {
        "id": expense.id,
        "date": expense.date.isoformat(),
        "amount": str(expense.amount.quantize(_CENT)),
        "category": expense.category,
        "description": expense.description,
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
) -> None:
    """Refuse unknown, missing and null fields, naming each one."""
    unknown = sorted(name for name in data if name not in allowed)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(unknown)}.")
    missing = [name for name in required if name not in data]
    if missing:
        raise ValidationError(f"Missing fields: {', '.join(missing)}.")
    null = [name for name in allowed if name in data and data[name] is None]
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
            values[name] = require_text(data[name], name.capitalize())
    return values


def parse_list_query(args: Mapping[str, str]) -> ListQuery:
    """Read the expense list's query string. Empty values count as absent."""
    unknown = sorted(name for name in args if name not in LIST_PARAMETERS)
    if unknown:
        raise ValidationError(f"Unknown query parameters: {', '.join(unknown)}.")
    given = {name: value.strip() for name, value in args.items() if value.strip()}
    filters: dict[str, Any] = {}
    if "q" in given:
        filters["text"] = given["q"]
    if "category" in given:
        filters["category"] = given["category"]
    if "start" in given:
        filters["start"] = _parameter("start", parse_date, given["start"])
    if "end" in given:
        filters["end"] = _parameter("end", parse_date, given["end"])
    if "min" in given:
        filters["min_amount"] = _parameter("min", parse_amount, given["min"])
    if "max" in given:
        filters["max_amount"] = _parameter("max", parse_amount, given["max"])
    if "sort" in given:
        filters["sort_by"] = given["sort"]
    order = given.get("order", "asc")
    if order not in ORDERS:
        raise ValidationError("Query parameter 'order' must be asc or desc.")
    filters["descending"] = order == "desc"
    return ListQuery(filters=filters, page=_page_number(given.get("page", "1")))


def _parameter(name: str, parse: Callable[[str], Any], text: str) -> Any:
    # Say which parameter was wrong; the parser's message alone does not.
    try:
        return parse(text)
    except ValidationError as exc:
        raise ValidationError(f"Query parameter '{name}': {exc}") from None


def _page_number(text: str) -> int:
    # isascii() stops digits such as "²", which isdigit() accepts but int()
    # cannot read.
    if not (text.isascii() and text.isdigit()) or int(text) < 1:
        raise ValidationError(
            "Query parameter 'page' must be a whole number of 1 or more."
        )
    return int(text)
