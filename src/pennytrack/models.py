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

_USER_FIELDS = ("date", "amount", "category", "description")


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
        _normalise_fields(self)


@dataclass(frozen=True)
class NewExpense:
    """An expense that is valid but not stored yet, so it has no ID.

    The repository assigns the ID when the expense is added.
    """

    date: datetime.date
    amount: Decimal
    category: str
    description: str

    def __post_init__(self) -> None:
        _normalise_fields(self)

    def with_id(self, expense_id: str) -> Expense:
        """Return the stored form of this expense under the given ID."""
        return Expense(
            id=expense_id,
            date=self.date,
            amount=self.amount,
            category=self.category,
            description=self.description,
        )


def _normalise_fields(item: Expense | NewExpense) -> None:
    """Validate the four user-supplied fields and store the cleaned values.

    Shared by Expense and NewExpense so the rules live in one place.
    """
    clean = (
        ensure_date(item.date),
        parse_amount(item.amount),
        require_text(item.category, "Category"),
        require_text(item.description, "Description"),
    )
    for name, value in zip(_USER_FIELDS, clean, strict=True):
        object.__setattr__(item, name, value)


def format_expense_id(number: int) -> str:
    """Return the display form of an ID number, e.g. EXP-0042 for 42."""
    return f"EXP-{number:04d}"


def parse_expense_id(expense_id: str) -> int:
    """Return the number in an expense ID, e.g. 42 for EXP-0042.

    Raises ValidationError if the ID is malformed.
    """
    return int(validate_expense_id(expense_id).removeprefix("EXP-"))


def next_expense_id(existing_ids: Iterable[str]) -> str:
    """Return the next unused ID: one higher than the largest existing number."""
    highest = max((parse_expense_id(i) for i in existing_ids), default=0)
    return format_expense_id(highest + 1)


def id_number(expense: Expense) -> int:
    """Return the numeric part of an expense's ID, e.g. 42 for EXP-0042.

    Used as a sort key so IDs order numerically (EXP-9999 before EXP-10000).
    """
    return parse_expense_id(expense.id)


def assign_ids(
    existing_ids: Iterable[str], new_expenses: Iterable[NewExpense]
) -> list[Expense]:
    """Give new expenses consecutive IDs after the highest existing ID.

    The result is the same as adding them one at a time with next_expense_id,
    but the existing IDs are read only once, so large batches stay fast.
    """
    first = max((parse_expense_id(i) for i in existing_ids), default=0) + 1
    return [
        new.with_id(format_expense_id(first + offset))
        for offset, new in enumerate(new_expenses)
    ]
