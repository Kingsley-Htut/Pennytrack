"""Questions about one account's expenses, answered inside Postgres (ADR 0040).

The rules are those of ``pennytrack.services`` and ``pennytrack.reporting``.
Python's calculations stay the ones that count: a test asks both the same
random questions and compares the answers.

Only this file builds SQL from parts. Every part is written here, and what a
visitor types is always sent separately from the SQL.
"""

import datetime
from collections.abc import Callable
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from pennytrack.money import from_cents, to_cents
from pennytrack.queries import (
    CategoryCount,
    ExpenseQueries,
    ExpenseQuestion,
    FoundExpenses,
    SpendingReport,
)
from pennytrack.reporting import GroupTotal, Summary, average
from pennytrack_hosted.postgres_repository import COLUMNS, PostgresExpenses

_CENT = Decimal("0.01")
_LARGEST = Decimal("999999999.99")

# The text of an ID as people see it, such as exp-0042, in small letters.
_ID_TEXT = "'exp-' || lpad(number::text, greatest(4, length(number::text)), '0')"
# strpos() looks for the exact characters. LIKE would treat % and _ specially.
_TEXT_MATCHES = f"""(
    strpos(casefold(description COLLATE "pg_unicode_fast") COLLATE "C", %s) > 0
    OR strpos(category_key, %s) > 0
    OR strpos({_ID_TEXT}, %s) > 0
)"""
_ORDER = {"date": "date", "amount": "amount_cents"}
_CATEGORY_COUNTS = """
    SELECT (array_agg(category ORDER BY number))[1], count(*)
    FROM pennytrack.expenses WHERE account_id = %s
    GROUP BY category_key ORDER BY min(number)
"""
_COUNT = "SELECT count(*) FROM pennytrack.expenses WHERE account_id = %s"


class PostgresQueries(PostgresExpenses, ExpenseQueries):
    """One account's expenses, with answers that Postgres works out."""

    def find(self, question: ExpenseQuestion, *, skip: int, most: int) -> FoundExpenses:
        """Return one part of the matches, and count them all."""
        where, values = _conditions(question)
        if where is None:
            return FoundExpenses((), 0)
        counted = f"SELECT count(*) FROM pennytrack.expenses WHERE {where}"
        total = int(self._rows(counted, *values)[0][0])
        # Also keeps a page number that is too long for Postgres away from it.
        if skip >= total:
            return FoundExpenses((), total)
        order = _ORDER[question.sort_by] + (" DESC" if question.descending else "")
        rows = self._rows(
            f"SELECT {COLUMNS} FROM pennytrack.expenses WHERE {where} "
            f"ORDER BY {order}, number LIMIT %s OFFSET %s",
            *values,
            most,
            skip,
        )
        return FoundExpenses(tuple(self._to_expense(row) for row in rows), total)

    def report(
        self, start: datetime.date | None = None, end: datetime.date | None = None
    ) -> SpendingReport:
        """Let Postgres add up each category in each month, then combine those."""
        where, values = _conditions(ExpenseQuestion(start=start, end=end))
        rows = self._rows(
            f"""
            SELECT extract(year FROM date)::int, extract(month FROM date)::int,
                category_key, min(number),
                (array_agg(category ORDER BY number))[1],
                count(*), sum(amount_cents)::bigint,
                min(amount_cents), max(amount_cents)
            FROM pennytrack.expenses WHERE {where} GROUP BY 1, 2, 3
            """,
            *values,
        )
        return _combine(rows)

    def category_counts(self) -> list[CategoryCount]:
        """Return each category in use and how many expenses use it."""
        return [CategoryCount(*row) for row in self._rows(_CATEGORY_COUNTS)]

    def count(self) -> int:
        """Return how many expenses the account has."""
        return int(self._rows(_COUNT)[0][0])


def _conditions(question: ExpenseQuestion) -> tuple[str | None, list[object]]:
    """Return the SQL condition and its values, or None if nothing can match.

    The account comes first, because ``_rows()`` always sends it first.
    """
    parts, values = ["account_id = %s"], []
    if question.text is not None:
        needle = question.text.strip().casefold()
        if not _can_be_stored(needle):
            return None, []
        parts.append(_TEXT_MATCHES)
        values += [needle] * 3
    if question.category is not None:
        key = question.category.strip().casefold()
        if not _can_be_stored(key):
            return None, []
        parts.append("category_key = %s")
        values.append(key)
    limits = (
        ("date >= %s", question.start),
        ("date <= %s", question.end),
        ("amount_cents >= %s", _cents(question.min_amount, ROUND_CEILING)),
        ("amount_cents <= %s", _cents(question.max_amount, ROUND_FLOOR)),
    )
    for part, value in limits:
        if value is not None:
            parts.append(part)
            values.append(value)
    return " AND ".join(parts), values


def _can_be_stored(text: str) -> bool:
    """Say whether Postgres could hold ``text``. If not, no expense has it."""
    try:
        return b"\0" not in text.encode()
    except UnicodeEncodeError:
        return False


def _cents(amount: Decimal | None, rounding: str) -> int | None:
    """Return a limit in whole cents that lets the same amounts through.

    A limit beyond every amount an expense can have is brought closer, so a
    huge number never reaches Postgres.
    """
    if amount is None:
        return None
    near = max(min(amount, _LARGEST + _CENT), Decimal(0))
    return to_cents(near.quantize(_CENT, rounding=rounding))


def _combine(rows: list[tuple]) -> SpendingReport:
    """Turn the totals of each category in each month into a report."""
    count = sum(row[5] for row in rows)
    total = from_cents(sum(row[6] for row in rows))
    if not rows:
        return SpendingReport(Summary(0, total, None, None, None), [], [])
    summary = Summary(
        count,
        total,
        average(total, count),
        from_cents(min(row[7] for row in rows)),
        from_cents(max(row[8] for row in rows)),
    )
    # The first expense of all gives a category its spelling.
    rows = sorted(rows, key=lambda row: row[3])
    categories = _add_up(rows, key=lambda row: row[2], label=lambda row: row[4])
    months = _add_up(
        rows,
        key=lambda row: (row[0], row[1]),
        label=lambda row: f"{row[0]:04d}-{row[1]:02d}",
    )
    return SpendingReport(
        summary,
        sorted(categories, key=lambda group: (-group.total, group.label.casefold())),
        sorted(months, key=lambda group: group.label),
    )


def _add_up(
    rows: list[tuple],
    *,
    key: Callable[[tuple], object],
    label: Callable[[tuple], str],
) -> list[GroupTotal]:
    """Return one total for each key, with the label of its first row."""
    labels: dict[object, str] = {}
    counts: dict[object, int] = {}
    cents: dict[object, int] = {}
    for row in rows:
        group = key(row)
        labels.setdefault(group, label(row))
        counts[group] = counts.get(group, 0) + row[5]
        cents[group] = cents.get(group, 0) + row[6]
    return [GroupTotal(labels[g], counts[g], from_cents(cents[g])) for g in labels]
