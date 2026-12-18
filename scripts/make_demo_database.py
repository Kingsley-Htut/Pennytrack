"""Build a demo database of synthetic expenses (Step 27b).

The manual UI checklist (docs/manual-ui-checklist.md) needs a database that
shows every state worth looking at: budgets that are OK, Approaching and
Exceeded, enough expenses for several pages, more categories than a chart
shows, all three kinds of category, a long description, accented text and a
large amount. Every value is made up.

The expenses are dated relative to "today", so the dashboard's current month
is always full. The script never writes over an existing file and never
writes inside ~/.pennytrack, where real data lives.

Usage (with the project's virtual environment active):
    python scripts/make_demo_database.py [PATH] [--today YYYY-MM-DD]
"""

import argparse
import datetime
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from decimal import Decimal
from pathlib import Path

from pennytrack.budget_service import BudgetService
from pennytrack.budgets import Month
from pennytrack.category_service import CategoryService
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository, default_database_path

DEFAULT_PATH = Path("/tmp/pennytrack-demo.db")
MONTHS = 7
CUSTOM_CATEGORIES = ("Pets", "Gifts")

# Spending that comes back every month: (day, amount, category, description).
# Days stop at 26, so they exist in every month.
REGULAR = (
    (1, "1850.00", "Housing", "Rent"),
    (2, "64.20", "Utilities", "Electricity bill"),
    (3, "92.40", "Food", "Weekly groceries"),
    (5, "38.00", "Transport", "Tram and train top-up"),
    (8, "24.00", "Entertainment", "Cinema tickets"),
    (10, "88.75", "Food", "Weekly groceries"),
    (12, "4.80", "Coffee", "Flat white"),
    (14, "36.50", "Health", "Pharmacy"),
    (17, "95.10", "Food", "Weekly groceries"),
    (19, "42.00", "Transport", "Tram and train top-up"),
    (21, "59.00", "Utilities", "Internet"),
    (24, "101.30", "Food", "Weekly groceries"),
    (26, "4.80", "Coffee", "Flat white"),
)

# Extra spending in the current month, chosen so its budgets land in all
# three states: Food at exactly 85%, Transport at 110%, Entertainment at 40%.
THIS_MONTH = (
    (9, "46.50", "Transport", "Taxi home in the rain"),
    (11, "65.00", "Gifts", "Birthday present for Sam"),
    (13, "1249.00", "Shopping", "Laptop repair"),
    (15, "18.40", "Food", "Caf\u00e9 cr\u00e8me and pastries"),
    (16, "38.50", "Transport", "Airport train"),
    (
        20,
        "114.05",
        "Food",
        "Weekend market: fruit, vegetables, bread, cheese and flowers for the "
        "week ahead",
    ),
    (22, "24.00", "Entertainment", "Concert tickets"),
)

# Earlier months spend a little more or less than the current one, so the
# month-by-month comparison has something to show. Rent never changes.
SCALE = (
    Decimal("1"),
    Decimal("0.93"),
    Decimal("1.07"),
    Decimal("0.96"),
    Decimal("1.04"),
    Decimal("0.90"),
    Decimal("1.10"),
)

# (category or None for overall, amount or None to stop, months before now)
BUDGETS = (
    (None, "4500.00", 6),
    ("Food", "550.00", 6),
    ("Food", "600.00", 2),
    ("Transport", "150.00", 6),
    ("Entertainment", "120.00", 6),
    ("Shopping", "200.00", 6),
    ("Shopping", None, 1),
    ("Pets", "80.00", 0),
)


def demo_expenses(today: datetime.date) -> Iterator[NewExpense]:
    """Yield the synthetic expenses, oldest month first, none after today."""
    current = Month.of(today)
    for months_ago in range(MONTHS - 1, -1, -1):
        month = current.plus(-months_ago)
        rows = REGULAR + (THIS_MONTH if months_ago == 0 else ())
        for day, amount, category, description in sorted(rows):
            value = Decimal(amount)
            if not category == "Housing":
                value = (value * SCALE[months_ago]).quantize(Decimal("0.01"))
            if months_ago == 0:
                day = min(day, today.day)
            yield NewExpense(
                date=datetime.date(month.year, month.month, day),
                amount=value,
                category=category,
                description=description,
            )


def refusal(path: Path) -> str | None:
    """Return why the demo database must not be written at ``path``, if so."""
    target = path.expanduser().resolve()
    real_data = default_database_path().parent.resolve()
    if target == real_data or real_data in target.parents:
        return (
            f"{target} is inside {real_data}, where your real data lives. "
            f"Choose another place, such as {DEFAULT_PATH}."
        )
    if target.exists():
        return f"{target} already exists. Delete it first, or choose another name."
    if not target.parent.is_dir():
        return f"The folder {target.parent} does not exist."
    return None


def build(path: Path, today: datetime.date) -> SqliteExpenseRepository:
    """Write the demo data into a new database at ``path``."""
    store = SqliteExpenseRepository(path)
    # Custom categories first: a name that expenses already use cannot be
    # added as a custom category.
    categories = CategoryService(store, store)
    for name in CUSTOM_CATEGORIES:
        categories.add_category(name)
    store.add_many(demo_expenses(today))
    budgets = BudgetService(store, store)
    current = Month.of(today)
    for category, amount, months_ago in BUDGETS:
        month = current.plus(-months_ago)
        if amount is None:
            budgets.stop_budget(category, month)
        else:
            budgets.set_budget(category, Decimal(amount), month)
    return store


def parse_day(text: str) -> datetime.date:
    """Read the --today option."""
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        message = f"not a date in YYYY-MM-DD form: {text}"
        raise argparse.ArgumentTypeError(message) from None


def main(argv: Sequence[str] | None = None) -> int:
    """Build the demo database and return the exit code."""
    parser = argparse.ArgumentParser(
        description="Build a demo database of synthetic expenses."
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=DEFAULT_PATH,
        help=f"the new database file (default: {DEFAULT_PATH})",
    )
    parser.add_argument(
        "--today",
        type=parse_day,
        default=datetime.date.today(),
        help="date the data as if today were YYYY-MM-DD (default: today)",
    )
    args = parser.parse_args(argv)

    problem = refusal(args.path)
    if problem is not None:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    path = args.path.expanduser().resolve()
    try:
        store = build(path, args.today)
    except Exception:
        # Leave no half-built database behind.
        path.unlink(missing_ok=True)
        raise

    expenses = store.list_all()
    levels = Counter(
        status.level.value
        for status in BudgetService(store, store).statuses(Month.of(args.today))
    )
    print(f"Created a demo database of synthetic expenses: {path}")
    print(
        f"  {len(expenses)} expenses from {expenses[0].date} to {args.today}, "
        f"{len(CUSTOM_CATEGORIES)} custom categories."
    )
    print(
        f"  Budgets this month: {levels['OK']} OK, {levels['Approaching']} "
        f"Approaching, {levels['Exceeded']} Exceeded."
    )
    print("To look at it, run:")
    print(f"  pennytrack serve --db-file {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
