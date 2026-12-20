"""How amounts and months are written on the web pages.

Shared by the page routes and the chart text, so a number or a month looks the
same everywhere. These functions only format; they never round money. The
currency symbol is passed in, so they stay pure (ADR 0018).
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


def format_amount(amount: Decimal, symbol: str = "") -> str:
    """Show an amount with two decimal places, thousands separators and a symbol.

    The symbol goes before the number and after any minus sign, as in -$12.50.
    A symbol with a letter in it, such as AUD or R$, is followed by a space
    (ADR 0018). Without a symbol, only the number is shown.
    """
    sign = "-" if amount < 0 else ""
    gap = " " if any(char.isalpha() for char in symbol) else ""
    return f"{sign}{symbol}{gap}{abs(amount):,.2f}"


def month_label(month: Month) -> str:
    """Return a month as words, such as "December 2026"."""
    return f"{MONTH_NAMES[month.month - 1]} {month.year}"


def date_label(day: datetime.date) -> str:
    """Return a date as words, such as "1 December 2026"."""
    return f"{day.day} {MONTH_NAMES[day.month - 1]} {day.year}"


def time_label(moment: datetime.datetime) -> str:
    """Return a moment as a short date and time, such as "20 Dec 2026, 14:05".

    It is shown in the moment's own time zone, which for backups is the local
    time at which they were made.
    """
    month = MONTH_NAMES[moment.month - 1][:3]
    return f"{moment.day} {month} {moment.year}, {moment:%H:%M}"


def size_label(size: int) -> str:
    """Return a file size in words, such as "84 KB" or "1.2 MB"."""
    if size < 1024:
        return f"{size} bytes" if not size == 1 else "1 byte"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"
