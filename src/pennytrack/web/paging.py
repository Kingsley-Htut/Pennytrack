"""Split a list into numbered pages (ui-design 6.4: 25 rows per page).

Used by the JSON API and by the expenses page.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from pennytrack.models import Expense
from pennytrack.queries import ExpenseQueries, ExpenseQuestion

PER_PAGE = 25

T = TypeVar("T")


@dataclass(frozen=True)
class Page(Generic[T]):
    """One page of results, plus what is needed to link to the others."""

    items: tuple[T, ...]
    number: int
    per_page: int
    total: int

    @property
    def pages(self) -> int:
        """Return how many pages there are; an empty list still has one."""
        return max(1, (self.total + self.per_page - 1) // self.per_page)


def paginate(items: Sequence[T], number: int, per_page: int = PER_PAGE) -> Page[T]:
    """Return page ``number`` (counting from 1) of ``items``.

    A page past the end is empty rather than an error, so a script that walks
    the pages can stop cleanly.
    """
    start = _items_before(number, per_page)
    return Page(tuple(items[start : start + per_page]), number, per_page, len(items))


def find_page(
    queries: ExpenseQueries,
    question: ExpenseQuestion,
    number: int,
    per_page: int = PER_PAGE,
) -> Page[Expense]:
    """Return page ``number`` of the expenses that match, as ``paginate`` does.

    Only that page has to be read, if the storage can find it by itself.
    """
    start = _items_before(number, per_page)
    found = queries.find(question, skip=start, most=per_page)
    return Page(found.items, number, per_page, found.total)


def _items_before(number: int, per_page: int) -> int:
    if number < 1:
        raise ValueError("Page numbers start at 1.")
    if per_page < 1:
        raise ValueError("A page must hold at least one item.")
    return (number - 1) * per_page
