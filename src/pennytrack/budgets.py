"""Budget models and alert calculations (requirements section 5, FR-14 to 17).

Everything here is pure: it takes data and returns data. The month is always
passed in, never read from the clock. Saving budgets belongs to another layer.
"""

import calendar
import datetime
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from pennytrack.models import Expense
from pennytrack.reporting import GroupTotal, summarise, totals_by_category
from pennytrack.validation import ValidationError, parse_amount, require_text

APPROACHING_FROM = Decimal("0.80")
_MONTH_PATTERN = re.compile(r"([0-9]{4})-([0-9]{2})")
_ZERO = Decimal("0.00")


@dataclass(frozen=True, order=True)
class Month:
    """A calendar month, written YYYY-MM."""

    year: int
    month: int

    def __post_init__(self) -> None:
        if not (1 <= self.year <= 9999 and 1 <= self.month <= 12):
            raise ValidationError(f"Not a real month: {self.year}-{self.month}.")

    @classmethod
    def parse(cls, text: str) -> "Month":
        """Return the month written as YYYY-MM."""
        match = _MONTH_PATTERN.fullmatch(require_text(text, "Month"))
        if match is None:
            raise ValidationError(f"Month must be in YYYY-MM format: {text!r}.")
        return cls(int(match.group(1)), int(match.group(2)))

    @classmethod
    def of(cls, day: datetime.date) -> "Month":
        """Return the month a date falls in."""
        return cls(day.year, day.month)

    @property
    def first_day(self) -> datetime.date:
        """Return the first day of the month."""
        return datetime.date(self.year, self.month, 1)

    @property
    def last_day(self) -> datetime.date:
        """Return the last day of the month."""
        days = calendar.monthrange(self.year, self.month)[1]
        return datetime.date(self.year, self.month, days)

    def plus(self, months: int) -> "Month":
        """Return the month ``months`` later, or earlier when negative.

        Raises ValidationError when the result falls outside years 1 to 9999.
        """
        year, index = divmod(self.year * 12 + self.month - 1 + months, 12)
        return Month(year, index + 1)

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class BudgetChange:
    """A budget amount that applies from a month onward.

    A category of None means the overall budget. An amount of None stops the
    budget from that month.
    """

    category: str | None
    effective_from: Month
    amount: Decimal | None

    def __post_init__(self) -> None:
        if self.category is not None:
            name = require_text(self.category, "Category")
            object.__setattr__(self, "category", name)
        if self.amount is not None:
            object.__setattr__(self, "amount", parse_amount(self.amount))


class AlertLevel(Enum):
    """How spending compares with a budget."""

    OK = "OK"
    APPROACHING = "Approaching"
    EXCEEDED = "Exceeded"


@dataclass(frozen=True)
class BudgetStatus:
    """One budget in one month. A category of None is the overall budget."""

    category: str | None
    amount: Decimal
    spent: Decimal

    @property
    def remaining(self) -> Decimal:
        """Budget minus spending. Negative when the budget is exceeded."""
        return self.amount - self.spent

    @property
    def percent_used(self) -> int:
        """Whole percentage used, rounded down. For display only."""
        return int(self.spent * 100 // self.amount)

    @property
    def level(self) -> AlertLevel:
        """The alert level, calculated from the exact amounts."""
        return alert_level(self.amount, self.spent)


def alert_level(budget: Decimal, spent: Decimal) -> AlertLevel:
    """Compare spending with a budget. Exactly the budget is Approaching."""
    if spent > budget:
        return AlertLevel.EXCEEDED
    if spent >= budget * APPROACHING_FROM:
        return AlertLevel.APPROACHING
    return AlertLevel.OK


def budgets_in_effect(
    changes: Iterable[BudgetChange], month: Month
) -> list[BudgetChange]:
    """Return the change that applies to each budget in the month.

    Stopped budgets and budgets that have not started are left out. The overall
    budget comes first, then categories by name. Two changes for the same
    budget and month are refused.
    """
    latest: dict[str | None, BudgetChange] = {}
    seen: set[tuple[str | None, Month]] = set()
    for change in changes:
        key = None if change.category is None else change.category.casefold()
        if (key, change.effective_from) in seen:
            raise ValidationError(
                f"Two budget changes for the same budget in {change.effective_from}."
            )
        seen.add((key, change.effective_from))
        if change.effective_from > month:
            continue
        current = latest.get(key)
        if current is None or change.effective_from > current.effective_from:
            latest[key] = change
    active = [change for change in latest.values() if change.amount is not None]
    return sorted(
        active,
        key=lambda c: (c.category is not None, (c.category or "").casefold()),
    )


def budget_statuses(
    changes: Iterable[BudgetChange], expenses: Iterable[Expense], month: Month
) -> list[BudgetStatus]:
    """Return the status of every budget that applies in the month."""
    in_month = [e for e in expenses if Month.of(e.date) == month]
    return statuses_from_totals(
        changes, summarise(in_month).total, totals_by_category(in_month), month
    )


def statuses_from_totals(
    changes: Iterable[BudgetChange],
    overall: Decimal,
    categories: Iterable[GroupTotal],
    month: Month,
) -> list[BudgetStatus]:
    """Return the statuses when the month's totals are already known."""
    by_category = {group.label.casefold(): group.total for group in categories}
    statuses = []
    for change in budgets_in_effect(changes, month):
        if change.category is None:
            spent = overall
        else:
            spent = by_category.get(change.category.casefold(), _ZERO)
        statuses.append(BudgetStatus(change.category, change.amount, spent))
    return statuses
