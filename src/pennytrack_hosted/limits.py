"""How much one account may keep and do online (FR-58, ADR 0043, ADR 0046).

One person must not use up what everybody shares: a free database, and a free
allowance of traffic. The Mac app has no limits.
"""

from pennytrack.repository import LimitReachedError
from pennytrack.validation import ValidationError

MAX_EXPENSES = 10_000
MAX_DESCRIPTION = 200
MAX_CATEGORY = 50
MAX_CUSTOM_CATEGORIES = 100
MAX_BUDGET_CHANGES = 1_000

# What is noted, and how often it may happen in any 24 hours.
FILE, EXPORT = "file", "export"
MOST_USES = {FILE: 20, EXPORT: 10}

_LENGTHS = {"Description": MAX_DESCRIPTION, "Category": MAX_CATEGORY}


def check_text(field: str, text: str) -> None:
    """Refuse a description or a category that is too long."""
    most = _LENGTHS[field]
    if len(text) > most:
        raise ValidationError(
            f"{field} can have at most {most} characters, and this has {len(text):,}."
        )


def check_expenses(stored: int, new: int) -> None:
    """Refuse more expenses than an account can have."""
    room = MAX_EXPENSES - stored
    if new <= room:
        return
    if room <= 0:
        raise LimitReachedError(
            f"You have reached the limit of {MAX_EXPENSES:,} expenses. Nothing was "
            "saved. Delete some you no longer need, or download everything first to "
            "keep a copy."
        )
    raise LimitReachedError(
        f"These {new:,} expenses do not fit. An account can have {MAX_EXPENSES:,}, and "
        f"yours has room for {room:,} more. Nothing was saved."
    )


def check_categories(stored: int) -> None:
    """Refuse one custom category too many."""
    if stored > MAX_CUSTOM_CATEGORIES:
        raise LimitReachedError(
            f"You have reached the limit of {MAX_CUSTOM_CATEGORIES} custom categories. "
            "Nothing was saved. Categories cannot be deleted, so use one that you have."
        )


def check_budget_changes(stored: int) -> None:
    """Refuse one budget change too many."""
    if stored > MAX_BUDGET_CHANGES:
        raise LimitReachedError(
            f"You have reached the limit of {MAX_BUDGET_CHANGES:,} budget changes. "
            "Nothing was saved. They cannot be deleted, but you can change the amount "
            "of a month that has one."
        )
