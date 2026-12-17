"""Chart data for the dashboard (FR-19, ADR 0007, ADR 0016).

Everything here is pure. It takes totals that reporting.py has already worked
out and returns what a template needs to draw horizontal bars: a label, the
exact total and a bar width. Widths are shares of the largest value on a 0 to
100 scale, as text for SVG attributes. Templates draw the bars, so every label
is escaped by the template engine. The one-sentence findings shown above each
chart are written here too, so they are tested without HTML.
"""

import calendar
import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from pennytrack.budgets import AlertLevel, Month
from pennytrack.reporting import GroupTotal
from pennytrack.validation import ValidationError
from pennytrack.web.formatting import format_amount, month_label

MAX_BARS = 6
MAX_MONTHS = 24
SCALE = Decimal(100)
_PLACES = Decimal("0.01")
_ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Bar:
    """One bar: what it stands for, its exact total and its drawn width."""

    label: str
    total: Decimal
    width: str


@dataclass(frozen=True)
class ComparedBars:
    """One category in two months, drawn on the same scale."""

    label: str
    first: Bar
    second: Bar

    @property
    def change(self) -> Decimal:
        """How much more (positive) or less was spent in the first month."""
        return self.first.total - self.second.total


def month_dates(month: Month) -> tuple[datetime.date, datetime.date]:
    """Return the first and last day of a month."""
    last_day = calendar.monthrange(month.year, month.month)[1]
    return (
        datetime.date(month.year, month.month, 1),
        datetime.date(month.year, month.month, last_day),
    )


def month_span(first: Month, last: Month) -> list[Month]:
    """Return every month from ``first`` to ``last``, at most MAX_MONTHS."""
    if first > last:
        raise ValidationError("The first month cannot be after the last month.")
    count = (last.year - first.year) * 12 + last.month - first.month + 1
    if count > MAX_MONTHS:
        raise ValidationError(
            f"Choose {MAX_MONTHS} months or fewer for spending over time."
        )
    return [first.plus(step) for step in range(count)]


def monthly_totals(
    groups: Sequence[GroupTotal], months: Sequence[Month]
) -> list[GroupTotal]:
    """Return one total per month, labelled in words.

    ``groups`` comes from totals_by_month(), which leaves out months with no
    spending. Those months appear here as 0.00, so the timeline has no gaps.
    """
    found = {group.label: group for group in groups}
    result = []
    for month in months:
        group = found.get(str(month))
        count, total = (0, _ZERO) if group is None else (group.count, group.total)
        result.append(GroupTotal(month_label(month), count, total))
    return result


def _other(groups: Sequence[GroupTotal]) -> GroupTotal:
    # Named by its size, so it is never mistaken for a category called Other.
    return GroupTotal(
        f"{len(groups)} other categories",
        sum(group.count for group in groups),
        sum((group.total for group in groups), _ZERO),
    )


def with_other(groups: Sequence[GroupTotal], limit: int = MAX_BARS) -> list[GroupTotal]:
    """Keep at most ``limit`` bars: the largest groups, then the rest added up.

    ``groups`` must be largest first, as totals_by_category() returns them.
    """
    if len(groups) <= limit:
        return list(groups)
    return [*groups[: limit - 1], _other(groups[limit - 1 :])]


def _width(total: Decimal, largest: Decimal) -> str:
    if largest == 0:
        return str(_ZERO)
    return str((total * SCALE / largest).quantize(_PLACES))


def bars(groups: Sequence[GroupTotal]) -> list[Bar]:
    """Measure one bar per group, the largest total filling the width."""
    largest = max((group.total for group in groups), default=_ZERO)
    return [
        Bar(group.label, group.total, _width(group.total, largest)) for group in groups
    ]


def compared(
    first: Sequence[GroupTotal],
    second: Sequence[GroupTotal],
    limit: int | None = MAX_BARS,
) -> list[ComparedBars]:
    """Pair the category totals of two months, measured on one scale.

    Categories are matched ignoring case and ordered by their combined total,
    largest first, then by name. With a ``limit``, the smallest are added up
    into one row; with None, every category is kept (for the table).
    """
    labels: dict[str, str] = {}
    totals: dict[str, list[Decimal]] = {}
    for side, groups in enumerate((first, second)):
        for group in groups:
            key = group.label.casefold()
            labels.setdefault(key, group.label)
            totals.setdefault(key, [_ZERO, _ZERO])[side] += group.total
    keys = sorted(totals, key=lambda key: (-sum(totals[key]), labels[key].casefold()))
    rows = [(labels[key], totals[key][0], totals[key][1]) for key in keys]
    if limit is not None and len(rows) > limit:
        rest = rows[limit - 1 :]
        rows = [
            *rows[: limit - 1],
            (
                f"{len(rest)} other categories",
                sum((row[1] for row in rest), _ZERO),
                sum((row[2] for row in rest), _ZERO),
            ),
        ]
    largest = max((max(row[1], row[2]) for row in rows), default=_ZERO)
    return [
        ComparedBars(
            label,
            Bar(label, one, _width(one, largest)),
            Bar(label, two, _width(two, largest)),
        )
        for label, one, two in rows
    ]


def category_finding(
    groups: Sequence[GroupTotal], total: Decimal, month: Month, symbol: str = ""
) -> str:
    """Say which category was largest. ``groups`` must be largest first.

    ``symbol`` is the currency symbol for the amounts (ADR 0018).
    """
    if not groups:
        return f"Nothing recorded for {month_label(month)}."
    top = groups[0]
    return (
        f"{top.label} was the largest category in {month_label(month)}: "
        f"{format_amount(top.total, symbol)} of {format_amount(total, symbol)} spent."
    )


def trend_finding(totals: Sequence[GroupTotal], symbol: str = "") -> str:
    """Sum up spending over time, naming the highest month (the first if tied)."""
    period = (
        f"in {totals[0].label}"
        if len(totals) == 1
        else f"from {totals[0].label} to {totals[-1].label}"
    )
    spent = sum((group.total for group in totals), _ZERO)
    if spent == 0:
        return f"No expenses {period}."
    top = max(totals, key=lambda group: group.total)
    return (
        f"{format_amount(spent, symbol)} spent {period}. The highest month was "
        f"{top.label}, at {format_amount(top.total, symbol)}."
    )


def comparison_finding(
    month: Month,
    spent: Decimal,
    other: Month,
    other_spent: Decimal,
    symbol: str = "",
) -> str:
    """Compare the total spent in two months."""
    difference = spent - other_spent
    if difference > 0:
        more = format_amount(difference, symbol)
        change = f"{more} more than in {month_label(other)}"
    elif difference < 0:
        less = format_amount(-difference, symbol)
        change = f"{less} less than in {month_label(other)}"
    else:
        change = f"the same as in {month_label(other)}"
    return f"{month_label(month)}: {format_amount(spent, symbol)} spent, {change}."


def attention_finding(levels: Sequence[AlertLevel], month: Month) -> str:
    """Say how many budgets are Approaching or Exceeded in a month."""
    total = len(levels)
    if total == 0:
        return f"No budgets apply in {month_label(month)}."
    needing = sum(1 for level in levels if level is not AlertLevel.OK)
    if needing == 0 and total == 1:
        return f"The only budget is within its limit in {month_label(month)}."
    if needing == 0:
        return f"All {total} budgets are within their limits in {month_label(month)}."
    noun = "budget" if total == 1 else "budgets"
    verb = "needs" if needing == 1 else "need"
    return f"{needing} of {total} {noun} {verb} attention in {month_label(month)}."
