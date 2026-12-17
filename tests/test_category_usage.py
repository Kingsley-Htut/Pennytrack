"""Tests for CategoryService.category_usage (Step 25b, FR-13)."""

import dataclasses
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.category_service import (
    CategoryService,
    CategorySource,
    CategoryUsage,
)
from pennytrack.models import NewExpense
from pennytrack.services import DEFAULT_CATEGORIES
from pennytrack.sqlite_repository import SqliteExpenseRepository


@pytest.fixture
def store(tmp_path: Path) -> SqliteExpenseRepository:
    return SqliteExpenseRepository(tmp_path / "test.db")


def service(store: SqliteExpenseRepository) -> CategoryService:
    return CategoryService(store, store)


def spend(store: SqliteExpenseRepository, *categories: str) -> None:
    """Store one synthetic expense in each of the given categories."""
    store.add_many(
        NewExpense(
            date=date(2026, 12, 1),
            amount=Decimal("1.00"),
            category=category,
            description="Item",
        )
        for category in categories
    )


def usage(store: SqliteExpenseRepository) -> dict[str, tuple[CategorySource, int]]:
    return {
        row.name: (row.source, row.expenses) for row in service(store).category_usage()
    }


def test_with_no_data_every_default_is_listed_and_unused(store) -> None:
    rows = service(store).category_usage()
    assert [row.name for row in rows] == sorted(DEFAULT_CATEGORIES, key=str.casefold)
    assert {(row.source, row.expenses) for row in rows} == {(CategorySource.DEFAULT, 0)}


def test_usage_lists_the_same_names_in_the_same_order(store) -> None:
    service(store).add_category("Pets")
    spend(store, "Gifts", "food", "apples")
    names = [row.name for row in service(store).category_usage()]
    assert names == service(store).list_categories()


def test_each_category_says_where_it_comes_from(store) -> None:
    service(store).add_category("Pets")
    spend(store, "Gifts", "Pets")
    found = usage(store)
    assert found["Food"] == (CategorySource.DEFAULT, 0)
    assert found["Pets"] == (CategorySource.CUSTOM, 1)
    assert found["Gifts"] == (CategorySource.EXPENSES, 1)


def test_expenses_count_under_a_category_ignoring_case(store) -> None:
    spend(store, "Food", "food", "FOOD", "Transport")
    found = usage(store)
    assert found["Food"] == (CategorySource.DEFAULT, 3)
    assert found["Transport"] == (CategorySource.DEFAULT, 1)
    assert "food" not in found


def test_case_is_ignored_beyond_a_to_z(store) -> None:
    spend(store, "Straße", "STRASSE")
    found = usage(store)
    assert found["Straße"] == (CategorySource.EXPENSES, 2)
    assert "STRASSE" not in found


def test_the_source_words_are_the_ones_the_page_shows() -> None:
    words = [source.value for source in CategorySource]
    assert words == ["Default", "Custom", "From expenses"]


def test_usage_rows_cannot_be_changed() -> None:
    row = CategoryUsage("Food", CategorySource.DEFAULT, 0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        row.expenses = 1  # type: ignore[misc]
