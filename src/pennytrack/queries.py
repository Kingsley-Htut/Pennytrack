"""Questions about many expenses at once: a page of a list, totals and counts.

The web app asks here instead of loading every expense itself. ``LoadedQueries``
answers for any storage by reading everything and calculating in Python, which
is what the Mac app does. A storage that can answer by itself, as Postgres can,
is an ``ExpenseQueries`` too (ADR 0040). Both must give the same answers, and
tests/test_queries_contract.py compares them.
"""

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

from pennytrack.models import Expense
from pennytrack.reporting import (
    GroupTotal,
    Summary,
    summarise,
    totals_by_category,
    totals_by_month,
)
from pennytrack.repository import ExpenseRepository
from pennytrack.services import (
    ExpenseService,
    filter_expenses,
    search_expenses,
    sort_expenses,
)


@dataclass(frozen=True)
class ExpenseQuestion:
    """Which expenses are wanted, and in which order.

    The fields are those of ``ExpenseService.find_expenses``. A question that
    makes no sense, such as a start after the end, raises ValidationError.
    """

    text: str | None = None
    start: datetime.date | None = None
    end: datetime.date | None = None
    category: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    sort_by: str = "date"
    descending: bool = False

    def __post_init__(self) -> None:
        # The functions that calculate also check. Asking them about no
        # expenses keeps each rule and its message in one place.
        if self.text is not None:
            search_expenses([], self.text)
        filter_expenses(
            [],
            start=self.start,
            end=self.end,
            category=self.category,
            min_amount=self.min_amount,
            max_amount=self.max_amount,
        )
        sort_expenses([], self.sort_by)


@dataclass(frozen=True)
class FoundExpenses:
    """Some of the expenses that match, and how many match in all."""

    items: tuple[Expense, ...]
    total: int


@dataclass(frozen=True)
class SpendingReport:
    """The figures for a range of dates."""

    summary: Summary
    categories: list[GroupTotal]
    months: list[GroupTotal]


@dataclass(frozen=True)
class CategoryCount:
    """A category that expenses use, ignoring case, and how many use it."""

    name: str
    expenses: int


class ExpenseQueries(ABC):
    """Answers questions about many expenses."""

    @abstractmethod
    def find(self, question: ExpenseQuestion, *, skip: int, most: int) -> FoundExpenses:
        """Return at most ``most`` matches after the first ``skip``."""

    @abstractmethod
    def report(
        self, start: datetime.date | None = None, end: datetime.date | None = None
    ) -> SpendingReport:
        """Return the figures for the expenses in the range, both days included."""

    @abstractmethod
    def category_counts(self) -> list[CategoryCount]:
        """Return the categories in use, each with its first expense's spelling.

        They come in the order in which they were first used.
        """

    @abstractmethod
    def count(self) -> int:
        """Return how many expenses there are."""


class LoadedQueries(ExpenseQueries):
    """Answers by reading every expense from any storage."""

    def __init__(self, repository: ExpenseRepository) -> None:
        self._repository = repository

    def find(self, question: ExpenseQuestion, *, skip: int, most: int) -> FoundExpenses:
        """Search, filter and sort everything, then take the part that is wanted."""
        found = ExpenseService(self._repository).find_expenses(**vars(question))
        return FoundExpenses(tuple(found[skip : skip + most]), len(found))

    def report(
        self, start: datetime.date | None = None, end: datetime.date | None = None
    ) -> SpendingReport:
        """Calculate the figures from the expenses in the range."""
        wanted = filter_expenses(self._repository.list_all(), start=start, end=end)
        return SpendingReport(
            summarise(wanted), totals_by_category(wanted), totals_by_month(wanted)
        )

    def category_counts(self) -> list[CategoryCount]:
        """Count the expenses of each category."""
        names: dict[str, str] = {}
        counts: dict[str, int] = {}
        for expense in self._repository.list_all():
            key = expense.category.casefold()
            names.setdefault(key, expense.category)
            counts[key] = counts.get(key, 0) + 1
        return [CategoryCount(names[key], counts[key]) for key in names]

    def count(self) -> int:
        """Count every expense."""
        return len(self._repository.list_all())


def queries_of(repository: ExpenseRepository) -> ExpenseQueries:
    """Return the storage itself if it can answer, or a calculator for it."""
    if isinstance(repository, ExpenseQueries):
        return repository
    return LoadedQueries(repository)
