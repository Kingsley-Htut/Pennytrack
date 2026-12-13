"""Domain model for PennyTrack."""

import datetime
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from pennytrack.validation import (
    ensure_date,
    parse_amount,
    require_text,
    validate_expense_id,
)


@dataclass(frozen=True)
class Expense:
    """A single recorded expense.

    Instances are immutable and validated on creation. To "edit" an expense,
    use dataclasses.replace(), which builds (and validates) a new instance.
    """

    id: str
    date: datetime.date
    amount: Decimal
    category: str
    description: str

    def __post_init__(self) -> None:
        # The dataclass is frozen, so normalised values must be written with
        # object.__setattr__. This is the standard pattern for frozen classes.
        object.__setattr__(self, "id", validate_expense_id(self.id))
        object.__setattr__(self, "date", ensure_date(self.date))
        object.__setattr__(self, "amount", parse_amount(self.amount))
        object.__setattr__(self, "category", require_text(self.category, "Category"))
        object.__setattr__(
            self, "description", require_text(self.description, "Description")
        )


def next_expense_id(existing_ids: Iterable[str]) -> str:
    """Return the next unused ID: one higher than the largest existing number."""
    highest = max(
        (int(validate_expense_id(i).removeprefix("EXP-")) for i in existing_ids),
        default=0,
    )
    return f"EXP-{highest + 1:04d}"


def id_number(expense: Expense) -> int:
    """Return the numeric part of an expense's ID, e.g. 42 for EXP-0042.

    Used as a sort key so IDs order numerically (EXP-9999 before EXP-10000).
    """
    return int(expense.id.removeprefix("EXP-"))
