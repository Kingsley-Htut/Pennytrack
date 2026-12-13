import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.models import Expense
from pennytrack.services import (
    ExpenseService,
    filter_expenses,
    search_expenses,
    sort_expenses,
)
from pennytrack.storage import JsonExpenseRepository
from pennytrack.validation import ValidationError

D = datetime.date


def make(
    expense_id: str, when: datetime.date, amount: str, category: str, text: str
) -> Expense:
    return Expense(expense_id, when, Decimal(amount), category, text)


DATA = [
    make("EXP-0001", D(2026, 1, 15), "10.00", "Food", "Weekly groceries"),
    make("EXP-0002", D(2026, 2, 10), "3.50", "Transport", "Bus ticket"),
    make("EXP-0003", D(2026, 2, 10), "25.00", "Food", "Restaurant dinner"),
    make("EXP-0004", D(2026, 3, 1), "100.00", "Housing", "Rent contribution"),
    make("EXP-0005", D(2025, 12, 31), "3.50", "Entertainment", "Cinema"),
]


def nums(expenses: list[Expense]) -> list[int]:
    """Return the numeric part of each ID, to keep assertions short."""
    return [int(e.id[4:]) for e in expenses]


# --- search_expenses ---


def test_search_matches_description_ignoring_case() -> None:
    assert nums(search_expenses(DATA, "GROCERIES")) == [1]


def test_search_matches_category() -> None:
    assert nums(search_expenses(DATA, "food")) == [1, 3]


def test_search_matches_id() -> None:
    assert nums(search_expenses(DATA, "exp-0004")) == [4]
    assert nums(search_expenses(DATA, "0002")) == [2]


def test_search_ignores_surrounding_whitespace() -> None:
    assert nums(search_expenses(DATA, "  bus ")) == [2]


def test_search_with_no_match_returns_empty_list() -> None:
    assert search_expenses(DATA, "zzz") == []


@pytest.mark.parametrize("query", ["", "   "])
def test_search_rejects_blank_query(query: str) -> None:
    with pytest.raises(ValidationError):
        search_expenses(DATA, query)


def test_search_accepts_any_iterable_and_keeps_order() -> None:
    assert nums(search_expenses(tuple(DATA), "food")) == [1, 3]


def test_search_does_not_change_its_input() -> None:
    data = list(DATA)
    result = search_expenses(data, "food")
    result.clear()
    assert data == DATA


# --- filter_expenses ---


def test_filter_without_criteria_returns_a_copy() -> None:
    result = filter_expenses(DATA)
    assert result == DATA
    assert result is not DATA


def test_filter_date_range_is_inclusive() -> None:
    result = filter_expenses(DATA, start=D(2026, 2, 10), end=D(2026, 2, 10))
    assert nums(result) == [2, 3]


def test_filter_start_only() -> None:
    assert nums(filter_expenses(DATA, start=D(2026, 2, 10))) == [2, 3, 4]


def test_filter_end_only() -> None:
    assert nums(filter_expenses(DATA, end=D(2026, 1, 31))) == [1, 5]


def test_filter_category_ignores_case_but_must_match_exactly() -> None:
    assert nums(filter_expenses(DATA, category="food")) == [1, 3]
    assert filter_expenses(DATA, category="foo") == []


def test_filter_min_amount_is_inclusive() -> None:
    assert nums(filter_expenses(DATA, min_amount=Decimal("25"))) == [3, 4]


def test_filter_max_amount_is_inclusive() -> None:
    assert nums(filter_expenses(DATA, max_amount=Decimal("3.50"))) == [2, 5]


def test_filter_amount_range() -> None:
    result = filter_expenses(
        DATA, min_amount=Decimal("3.50"), max_amount=Decimal("25.00")
    )
    assert nums(result) == [1, 2, 3, 5]


def test_filter_criteria_combine_with_and() -> None:
    result = filter_expenses(DATA, category="Food", min_amount=Decimal("20"))
    assert nums(result) == [3]


def test_filter_does_not_change_its_input() -> None:
    data = list(DATA)
    filter_expenses(data, category="Food").clear()
    assert data == DATA


@pytest.mark.parametrize(
    "criteria",
    [
        {"start": D(2026, 3, 1), "end": D(2026, 1, 1)},
        {"min_amount": Decimal("10"), "max_amount": Decimal("5")},
        {"start": "2026-01-01"},
        {"end": datetime.datetime(2026, 1, 1, 12, 0)},
        {"min_amount": 5.0},
        {"max_amount": Decimal("NaN")},
        {"category": "   "},
    ],
)
def test_filter_rejects_invalid_criteria(criteria: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        filter_expenses(DATA, **criteria)  # type: ignore[arg-type]


# --- sort_expenses ---


def test_sort_by_date_ascending_is_the_default() -> None:
    assert nums(sort_expenses(DATA)) == [5, 1, 2, 3, 4]


def test_sort_by_date_descending_keeps_ids_ascending_within_ties() -> None:
    assert nums(sort_expenses(DATA, "date", descending=True)) == [4, 2, 3, 1, 5]


def test_sort_by_amount_ascending() -> None:
    assert nums(sort_expenses(DATA, "amount")) == [2, 5, 1, 3, 4]


def test_sort_by_amount_descending() -> None:
    assert nums(sort_expenses(DATA, "amount", descending=True)) == [4, 3, 1, 2, 5]


def test_sort_breaks_ties_by_id_number_not_text() -> None:
    same_day = D(2026, 5, 5)
    data = [
        make("EXP-10000", same_day, "5.00", "Food", "b"),
        make("EXP-9999", same_day, "5.00", "Food", "a"),
    ]
    assert nums(sort_expenses(data)) == [9999, 10000]


def test_sort_returns_a_new_list_and_leaves_input_alone() -> None:
    data = list(DATA)
    result = sort_expenses(data, "amount", descending=True)
    assert data == DATA
    assert result is not data


def test_sort_accepts_any_iterable() -> None:
    assert nums(sort_expenses(tuple(DATA))) == [5, 1, 2, 3, 4]


def test_sort_rejects_unknown_field() -> None:
    with pytest.raises(ValidationError, match="date, amount"):
        sort_expenses(DATA, "colour")


# --- ExpenseService.find_expenses ---


@pytest.fixture
def seeded(tmp_path: Path) -> ExpenseService:
    service = ExpenseService(JsonExpenseRepository(tmp_path / "expenses.json"))
    for expense in DATA:  # IDs are generated, so they become EXP-0001..0005
        service.add_expense(
            expense.date, expense.amount, expense.category, expense.description
        )
    return service


def test_find_without_criteria_returns_everything_sorted_by_date(
    seeded: ExpenseService,
) -> None:
    assert nums(seeded.find_expenses()) == [5, 1, 2, 3, 4]


def test_find_combines_search_filter_and_sort(seeded: ExpenseService) -> None:
    result = seeded.find_expenses(text="food", sort_by="amount", descending=True)
    assert nums(result) == [3, 1]


def test_find_applies_every_criterion(seeded: ExpenseService) -> None:
    result = seeded.find_expenses(
        start=D(2026, 2, 1), end=D(2026, 2, 28), category="food"
    )
    assert nums(result) == [3]


def test_find_does_not_change_stored_data(
    seeded: ExpenseService, tmp_path: Path
) -> None:
    path = tmp_path / "expenses.json"
    before = path.read_bytes()
    seeded.find_expenses(sort_by="amount", descending=True)
    assert path.read_bytes() == before
    assert nums(seeded.list_expenses()) == [1, 2, 3, 4, 5]


def test_find_validates_arguments_even_when_there_is_no_data(
    tmp_path: Path,
) -> None:
    empty = ExpenseService(JsonExpenseRepository(tmp_path / "expenses.json"))
    assert empty.find_expenses() == []
    with pytest.raises(ValidationError):
        empty.find_expenses(sort_by="colour")
    with pytest.raises(ValidationError):
        empty.find_expenses(start=D(2026, 3, 1), end=D(2026, 1, 1))
