"""What every storage must do with budgets, categories and settings (ADR 0039).

``test_repository_contract.py`` does the same for expenses. Each test runs on
SQLite and on Postgres, so the two editions cannot drift apart.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.budget_service import BudgetService
from pennytrack.budgets import BudgetChange, Month
from pennytrack.category_service import CategoryService
from pennytrack.settings_service import SettingsService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.validation import ValidationError
from pennytrack.web.edition import Storage


@pytest.fixture(params=["sqlite", "postgres"])
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Storage:
    if request.param == "postgres":
        return request.getfixturevalue("postgres_storage")
    return SqliteExpenseRepository(tmp_path / "test.db")


def change(category: str | None, month: str, amount: str | None) -> BudgetChange:
    value = None if amount is None else Decimal(amount)
    return BudgetChange(category, Month.parse(month), value)


# Budgets


def test_a_new_storage_has_no_budgets(storage: Storage) -> None:
    assert storage.list_budget_changes() == []


def test_budgets_come_back_by_month_and_then_as_added(storage: Storage) -> None:
    changes = [
        change("Food", "2026-03", "10.00"),
        change(None, "2026-01", "99.00"),
        change("Transport", "2026-01", "5.00"),
        change("Food", "0001-01", "0.01"),
        change("Food", "9999-12", "999999999.99"),
    ]
    for item in changes:
        storage.save_budget_change(item)
    assert storage.list_budget_changes() == [
        changes[3],
        changes[1],
        changes[2],
        changes[0],
        changes[4],
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Food", "FOOD"),
        ("Caf\u00e9", "CAF\u00c9"),
        ("Stra\u00dfe", "STRASSE"),
        (None, None),
    ],
)
def test_the_same_budget_in_a_month_is_replaced(
    storage: Storage, first: str | None, second: str | None
) -> None:
    storage.save_budget_change(change(first, "2026-12", "10.00"))
    storage.save_budget_change(change("Other", "2026-12", "7.00"))
    storage.save_budget_change(change(second, "2026-12", None))
    storage.save_budget_change(change(second, "2027-01", "20.00"))
    # The new spelling and amount, in the old place.
    assert storage.list_budget_changes() == [
        change(second, "2026-12", None),
        change("Other", "2026-12", "7.00"),
        change(second, "2027-01", "20.00"),
    ]


def test_budgets_work_through_their_service(storage: Storage) -> None:
    service = BudgetService(storage, storage)
    december = Month.parse("2026-12")
    service.set_budget(None, Decimal("100.00"), december)
    service.set_budget("Caf\u00e9", Decimal("20.00"), december)
    with pytest.raises(ValidationError, match="no 'Pets' budget"):
        service.stop_budget("Pets", december)
    service.stop_budget("CAF\u00c9", december.plus(1))
    assert [s.category for s in service.statuses(december)] == [None, "Caf\u00e9"]
    assert [s.category for s in service.statuses(december.plus(1))] == [None]


# Categories


def test_custom_categories_come_back_as_added(storage: Storage) -> None:
    names = ["Pets", "\u00c9clair", "\u98df\u8d39", "Gifts '); DROP TABLE x;--"]
    assert storage.list_custom_categories() == []
    for name in names:
        storage.add_custom_category(name)
    assert storage.list_custom_categories() == names


@pytest.mark.parametrize("again", ["Caf\u00e9", "CAF\u00c9", "caf\u00e9", "FOOD"])
def test_a_category_that_exists_is_refused(storage: Storage, again: str) -> None:
    service = CategoryService(storage, storage)
    service.add_category("Caf\u00e9")
    with pytest.raises(ValidationError, match=f"The category '{again}' already"):
        service.add_category(again)
    assert storage.list_custom_categories() == ["Caf\u00e9"]


def test_categories_are_listed_in_the_same_order(storage: Storage) -> None:
    service = CategoryService(storage, storage)
    for name in ("zoo", "\u00c9clair", "apple", "\u00d1and\u00fa", "Banana"):
        service.add_category(name)
    listed = service.list_categories()
    assert listed == sorted(listed, key=str.casefold)
    assert listed[0] == "apple"
    assert listed[-1] == "\u00f1and\u00fa".capitalize()


# Settings


def test_a_setting_is_unknown_until_it_is_saved(storage: Storage) -> None:
    assert storage.get_setting("made-up") is None
    storage.save_setting("made-up", "one")
    storage.save_setting("made-up", "two")
    storage.save_setting("Made-up", "other")
    assert storage.get_setting("made-up") == "two"
    assert storage.get_setting("Made-up") == "other"


def test_the_currency_symbol_starts_as_a_dollar(storage: Storage) -> None:
    service = SettingsService(storage)
    assert service.currency_symbol() == "$"
    service.set_currency_symbol(" \u20ac ")
    assert service.currency_symbol() == "\u20ac"


def test_an_empty_value_is_kept(storage: Storage) -> None:
    storage.save_setting("made-up", "")
    assert storage.get_setting("made-up") == ""
