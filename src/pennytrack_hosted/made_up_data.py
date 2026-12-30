"""Made-up expenses and budgets, to look around before adding anything (FR-57).

They are dated relative to today, so the present month is never empty. The script
``make_demo_database.py`` uses the same expenses for a database on a Mac.
"""

import datetime
from collections.abc import Iterator
from decimal import Decimal

from pennytrack.budgets import BudgetChange, Month
from pennytrack.models import NewExpense

MONTHS = 7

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

# (category or None for overall, amount, months before now). This month they are in
# all three states.
BUDGETS = (
    (None, "4500.00", 6),
    ("Food", "550.00", 6),
    ("Food", "600.00", 2),
    ("Transport", "150.00", 6),
    ("Entertainment", "120.00", 6),
)


def made_up_expenses(today: datetime.date) -> Iterator[NewExpense]:
    """Yield the made-up expenses, oldest month first, none after today."""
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


def made_up_budgets(today: datetime.date) -> list[BudgetChange]:
    """Return the made-up budget changes."""
    current = Month.of(today)
    return [
        BudgetChange(category, current.plus(-months_ago), Decimal(amount))
        for category, amount, months_ago in BUDGETS
    ]
