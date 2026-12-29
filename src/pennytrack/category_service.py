"""Category use cases: list and add categories (FR-13).

The database blocks a duplicate custom name only for the letters A to Z
(ADR 0008), so this service compares every name with casefold() first.
"""

import enum
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pennytrack.queries import CategoryCount, queries_of
from pennytrack.repository import CategoryRepository, ExpenseRepository
from pennytrack.services import DEFAULT_CATEGORIES
from pennytrack.validation import ValidationError, require_plain_text


class CategorySource(enum.Enum):
    """Where a listed category comes from. The value is the word shown for it."""

    DEFAULT = "Default"
    CUSTOM = "Custom"
    EXPENSES = "From expenses"


@dataclass(frozen=True)
class CategoryUsage:
    """One listed category, where it comes from and how many expenses use it."""

    name: str
    source: CategorySource
    expenses: int


class CategoryService:
    """List the categories and add custom ones."""

    def __init__(
        self, expenses: ExpenseRepository, categories: CategoryRepository
    ) -> None:
        self._expenses = expenses
        self._categories = categories

    def list_categories(self) -> list[str]:
        """Return defaults, custom names and names in use, sorted ignoring case.

        A name that appears more than once ignoring case is listed once, with
        the spelling of the first source: defaults, then custom, then used.
        """
        return _merge(
            self._categories.list_custom_categories(),
            queries_of(self._expenses).category_counts(),
        )

    def category_usage(self) -> list[CategoryUsage]:
        """Return every listed category, its source and how many expenses use it.

        The names and their order are those of list_categories(). An expense
        counts under a category when the names match ignoring case, the same
        rule budgets use (FR-14).
        """
        custom = self._categories.list_custom_categories()
        used = queries_of(self._expenses).category_counts()
        counts = {item.name.casefold(): item.expenses for item in used}
        defaults = {name.casefold() for name in DEFAULT_CATEGORIES}
        custom_names = {name.casefold() for name in custom}
        usage = []
        for name in _merge(custom, used):
            key = name.casefold()
            if key in defaults:
                source = CategorySource.DEFAULT
            elif key in custom_names:
                source = CategorySource.CUSTOM
            else:
                source = CategorySource.EXPENSES
            usage.append(CategoryUsage(name, source, counts.get(key, 0)))
        return usage

    def add_category(self, name: str) -> str:
        """Add a custom category and return its trimmed name.

        Refused when it is empty or matches an existing category ignoring case.
        """
        clean = require_plain_text(name, "Category")
        if clean.casefold() in {item.casefold() for item in self.list_categories()}:
            raise ValidationError(f"The category {clean!r} already exists.")
        self._categories.add_custom_category(clean)
        return clean


def _merge(custom: Sequence[str], used: Iterable[CategoryCount]) -> list[str]:
    """Return defaults, custom names and names in use, once each ignoring case."""
    names = [*DEFAULT_CATEGORIES, *custom, *(item.name for item in used)]
    unique: dict[str, str] = {}
    for name in names:
        unique.setdefault(name.casefold(), name)
    return sorted(unique.values(), key=str.casefold)
