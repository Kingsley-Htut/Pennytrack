"""Category use cases: list and add categories (FR-13).

The database blocks a duplicate custom name only for the letters A to Z
(ADR 0008), so this service compares every name with casefold() first.
"""

from pennytrack.repository import CategoryRepository, ExpenseRepository
from pennytrack.services import DEFAULT_CATEGORIES
from pennytrack.validation import ValidationError, require_text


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
        names = [
            *DEFAULT_CATEGORIES,
            *self._categories.list_custom_categories(),
            *(expense.category for expense in self._expenses.list_all()),
        ]
        unique: dict[str, str] = {}
        for name in names:
            unique.setdefault(name.casefold(), name)
        return sorted(unique.values(), key=str.casefold)

    def add_category(self, name: str) -> str:
        """Add a custom category and return its trimmed name.

        Refused when it is empty or matches an existing category ignoring case.
        """
        clean = require_text(name, "Category")
        if clean.casefold() in {item.casefold() for item in self.list_categories()}:
            raise ValidationError(f"The category {clean!r} already exists.")
        self._categories.add_custom_category(clean)
        return clean
