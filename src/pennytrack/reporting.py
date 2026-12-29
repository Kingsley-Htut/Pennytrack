"""Report calculations.

Everything here is a pure function: it takes expenses and returns plain data.
Nothing prints, reads files or changes its input, so terminal formatting can
live in cli.py.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from pennytrack.models import Expense, id_number

_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Summary:
    """Headline figures for a set of expenses.

    For an empty set, count is 0, total is 0.00 and the rest are None.
    """

    count: int
    total: Decimal
    average: Decimal | None
    minimum: Decimal | None
    maximum: Decimal | None


@dataclass(frozen=True)
class GroupTotal:
    """The count and total of one group, such as a category or a month."""

    label: str
    count: int
    total: Decimal


def average(total: Decimal, count: int) -> Decimal:
    """Return the average, rounded half-up to two decimal places."""
    return (total / count).quantize(_CENT, rounding=ROUND_HALF_UP)


def summarise(expenses: Iterable[Expense]) -> Summary:
    """Return count, total, average, smallest and largest amount.

    The total is exact. The average is rounded half-up to two decimal places.
    """
    amounts = [expense.amount for expense in expenses]
    if not amounts:
        return Summary(0, _ZERO, None, None, None)
    # Starting from 0.00 keeps the total at two decimal places.
    total = sum(amounts, _ZERO)
    mean = average(total, len(amounts))
    return Summary(len(amounts), total, mean, min(amounts), max(amounts))


def totals_by_category(expenses: Iterable[Expense]) -> list[GroupTotal]:
    """Return totals per category, largest total first, then by name.

    Categories that differ only in case are one group. The label is the
    spelling used by the lowest-numbered expense, so the result does not
    depend on the order of the input.
    """
    labels: dict[str, str] = {}
    counts: dict[str, int] = {}
    totals: dict[str, Decimal] = {}
    for expense in sorted(expenses, key=id_number):
        key = expense.category.casefold()
        labels.setdefault(key, expense.category)
        counts[key] = counts.get(key, 0) + 1
        totals[key] = totals.get(key, _ZERO) + expense.amount
    groups = [GroupTotal(labels[key], counts[key], totals[key]) for key in totals]
    return sorted(groups, key=lambda group: (-group.total, group.label.casefold()))


def totals_by_month(expenses: Iterable[Expense]) -> list[GroupTotal]:
    """Return totals per calendar month, oldest first, labelled "YYYY-MM"."""
    counts: dict[tuple[int, int], int] = {}
    totals: dict[tuple[int, int], Decimal] = {}
    for expense in expenses:
        key = (expense.date.year, expense.date.month)
        counts[key] = counts.get(key, 0) + 1
        totals[key] = totals.get(key, _ZERO) + expense.amount
    return [
        GroupTotal(
            f"{year:04d}-{month:02d}", counts[(year, month)], totals[(year, month)]
        )
        for year, month in sorted(totals)
    ]
