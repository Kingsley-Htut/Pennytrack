"""Tests for the category service, using in-memory stand-ins for storage."""

import datetime
from decimal import Decimal

import pytest

from pennytrack.category_service import CategoryService
from pennytrack.models import Expense
from pennytrack.services import DEFAULT_CATEGORIES
from pennytrack.validation import ValidationError


class FakeExpenses:
    def __init__(self, *categories: str) -> None:
        self._expenses = [
            Expense(
                id=f"EXP-{number:04d}",
                date=datetime.date(2027, 1, 15),
                amount=Decimal("1.00"),
                category=category,
                description="Synthetic",
            )
            for number, category in enumerate(categories, start=1)
        ]

    def list_all(self) -> list[Expense]:
        return list(self._expenses)


class FakeCategories:
    def __init__(self, *names: str) -> None:
        self.names = list(names)

    def list_custom_categories(self) -> list[str]:
        return list(self.names)

    def add_custom_category(self, name: str) -> None:
        self.names.append(name)


def make(
    custom: tuple[str, ...] = (), used: tuple[str, ...] = ()
) -> tuple[CategoryService, FakeCategories]:
    categories = FakeCategories(*custom)
    return CategoryService(FakeExpenses(*used), categories), categories


def test_lists_defaults_custom_and_used_sorted_ignoring_case() -> None:
    service, _ = make(custom=("pets",), used=("Gym",))
    expected = sorted({*DEFAULT_CATEGORIES, "pets", "Gym"}, key=str.casefold)
    assert service.list_categories() == expected


def test_a_name_that_differs_only_by_case_is_listed_once() -> None:
    service, _ = make(custom=("Pets",), used=("pets", "FOOD"))
    names = service.list_categories()
    assert [n for n in names if n.casefold() == "pets"] == ["Pets"]
    assert [n for n in names if n.casefold() == "food"] == ["Food"]


def test_add_category_stores_the_trimmed_name() -> None:
    service, categories = make()
    assert service.add_category("  Pets  ") == "Pets"
    assert categories.names == ["Pets"]
    assert "Pets" in service.list_categories()


@pytest.mark.parametrize("name", ["food", "FOOD", " Food "])
def test_a_default_category_cannot_be_added_again(name: str) -> None:
    service, categories = make()
    with pytest.raises(ValidationError, match="already exists"):
        service.add_category(name)
    assert categories.names == []


def test_a_custom_or_used_category_cannot_be_added_again() -> None:
    service, _ = make(custom=("Pets",), used=("Gym",))
    with pytest.raises(ValidationError, match="already exists"):
        service.add_category("pets")
    with pytest.raises(ValidationError, match="already exists"):
        service.add_category("GYM")


def test_names_are_compared_beyond_a_to_z() -> None:
    service, _ = make(custom=("\u00c9clair",))
    with pytest.raises(ValidationError, match="already exists"):
        service.add_category("\u00e9clair")


@pytest.mark.parametrize("name", ["", "   "])
def test_an_empty_name_is_refused(name: str) -> None:
    service, categories = make()
    with pytest.raises(ValidationError):
        service.add_category(name)
    assert categories.names == []


def test_a_custom_category_with_a_control_character_is_refused() -> None:
    service, categories = make()
    with pytest.raises(ValidationError, match="Category cannot contain"):
        service.add_category("Pets\x1b")
    assert categories.names == []
