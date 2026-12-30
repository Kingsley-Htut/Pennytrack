"""Build a demo database of synthetic expenses (Step 27b).

The manual UI checklist (docs/manual-ui-checklist.md) needs a database that
shows every state worth looking at: budgets that are OK, Approaching and
Exceeded, enough expenses for several pages, more categories than a chart
shows, all three kinds of category, a long description, accented text and a
large amount. Every value is made up. The expenses are those that a member of the
hosted edition can add to look around (pennytrack_hosted.made_up_data).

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
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from pennytrack.budget_service import BudgetService
from pennytrack.budgets import Month
from pennytrack.category_service import CategoryService
from pennytrack.sqlite_repository import SqliteExpenseRepository, default_database_path
from pennytrack_hosted.made_up_data import made_up_expenses

DEFAULT_PATH = Path("/tmp/pennytrack-demo.db")
CUSTOM_CATEGORIES = ("Pets", "Gifts")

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
    store.add_many(made_up_expenses(today))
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
