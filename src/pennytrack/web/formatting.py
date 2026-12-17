"""How amounts and months are written on the web pages.

Shared by the page routes and the chart text, so a number or a month looks the
same everywhere. These functions only format; they never round money.
"""

import datetime
from decimal import Decimal

from pennytrack.budgets import Month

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


def format_amount(amount: Decimal) -> str:
    """Show an amount with two decimal places and thousands separators."""
    return f"{amount:,.2f}"


def month_label(month: Month) -> str:
    """Return a month as words, such as "December 2026"."""
    return f"{MONTH_NAMES[month.month - 1]} {month.year}"


def date_label(day: datetime.date) -> str:
    """Return a date as words, such as "1 December 2026"."""
    return f"{day.day} {MONTH_NAMES[day.month - 1]} {day.year}"
