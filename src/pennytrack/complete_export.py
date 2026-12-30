"""The complete export: everything PennyTrack keeps about a person (FR-54, ADR 0043).

One JSON file, the same in both editions. ``docs/complete-export.md`` describes it
for people and programs. This module only turns data into the file. The editions
say what they add, and how the person gets it.
"""

import datetime
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pennytrack.budgets import BudgetChange
from pennytrack.models import Expense

FORMAT = "pennytrack-complete-export"
# Goes up when an older PennyTrack could misread a newer file.
FORMAT_VERSION = 1


@dataclass(frozen=True)
class EditionPart:
    """What one edition adds to the file."""

    # Which PennyTrack this is, such as "Mac".
    name: str
    settings: Mapping[str, str | None] = field(default_factory=dict)
    # Who the person is. None where there are no accounts.
    account: Mapping[str, Any] | None = None


def file_name(day: datetime.date) -> str:
    """Return the file's name, with the day so that copies can be told apart."""
    return f"pennytrack-everything-{day.isoformat()}.json"


def moment(time: datetime.datetime) -> str:
    """Return a moment in UTC, such as 2026-12-30T10:25:00Z."""
    return time.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def complete_export(
    expenses: Sequence[Expense],
    budget_changes: Sequence[BudgetChange],
    custom_categories: Sequence[str],
    settings: Mapping[str, str | None],
    *,
    version: str,
    made_at: datetime.datetime,
    part: EditionPart,
) -> bytes:
    """Return the whole file.

    Amounts are text, because many programs would round a number. The summary lets
    whoever reads the file check that nothing is missing.
    """
    document: dict[str, Any] = {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "made_by": f"PennyTrack {version} ({part.name})",
        "made_at": moment(made_at),
        "summary": {
            "expenses": len(expenses),
            "total": str(_total(expenses)),
            "budget_changes": len(budget_changes),
            "custom_categories": len(custom_categories),
        },
        "settings": {**settings, **part.settings},
        "custom_categories": list(custom_categories),
        "budget_changes": [_budget_change(change) for change in budget_changes],
        "expenses": [_expense(expense) for expense in expenses],
    }
    if part.account is not None:
        document["account"] = dict(part.account)
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()


def _total(expenses: Iterable[Expense]) -> Decimal:
    return sum((expense.amount for expense in expenses), Decimal("0.00"))


def _expense(expense: Expense) -> dict[str, str]:
    return {
        "id": expense.id,
        "date": expense.date.isoformat(),
        "amount": str(expense.amount),
        "category": expense.category,
        "description": expense.description,
    }


def _budget_change(change: BudgetChange) -> dict[str, str | None]:
    """No category is the overall budget. No amount stops a budget."""
    return {
        "category": change.category,
        "from": str(change.effective_from),
        "amount": None if change.amount is None else str(change.amount),
    }
