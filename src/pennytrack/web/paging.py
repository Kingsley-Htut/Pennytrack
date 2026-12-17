"""Split a list into numbered pages (ui-design 6.4: 25 rows per page).

Used by the JSON API now and by the expenses page in Step 22.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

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
    if number < 1:
        raise ValueError("Page numbers start at 1.")
    if per_page < 1:
        raise ValueError("A page must hold at least one item.")
    start = (number - 1) * per_page
    return Page(tuple(items[start : start + per_page]), number, per_page, len(items))
