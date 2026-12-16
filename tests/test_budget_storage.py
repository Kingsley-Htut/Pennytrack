"""Tests for storing budgets and custom categories in SQLite."""

from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.budgets import BudgetChange, Month
from pennytrack.migrations import MIGRATIONS, open_database
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository

JAN = Month(2027, 1)
FEB = Month(2027, 2)


@pytest.fixture
def repository(tmp_path: Path) -> SqliteExpenseRepository:
    return SqliteExpenseRepository(tmp_path / "pennytrack.db")


def change(category: str | None, month: Month, amount: str | None) -> BudgetChange:
    return BudgetChange(category, month, None if amount is None else Decimal(amount))


def test_budget_changes_round_trip_in_month_order(
    repository: SqliteExpenseRepository,
) -> None:
    saved = [
        change("Groceries", FEB, None),
        change(None, JAN, "500.00"),
        change("Groceries", JAN, "300.00"),
    ]
    for item in saved:
        repository.save_budget_change(item)
    assert repository.list_budget_changes() == [saved[1], saved[2], saved[0]]


def test_an_empty_database_has_no_budget_changes(
    repository: SqliteExpenseRepository,
) -> None:
    assert repository.list_budget_changes() == []


def test_the_same_budget_and_month_is_replaced_ignoring_case(
    repository: SqliteExpenseRepository,
) -> None:
    repository.save_budget_change(change("Groceries", JAN, "300.00"))
    repository.save_budget_change(change("groceries", JAN, "400.00"))
    assert repository.list_budget_changes() == [change("groceries", JAN, "400.00")]


def test_the_overall_budget_is_replaced_for_the_same_month(
    repository: SqliteExpenseRepository,
) -> None:
    repository.save_budget_change(change(None, JAN, "500.00"))
    repository.save_budget_change(change(None, JAN, "600.00"))
    repository.save_budget_change(change(None, FEB, "700.00"))
    assert repository.list_budget_changes() == [
        change(None, JAN, "600.00"),
        change(None, FEB, "700.00"),
    ]


def test_overall_and_category_budgets_do_not_replace_each_other(
    repository: SqliteExpenseRepository,
) -> None:
    repository.save_budget_change(change(None, JAN, "500.00"))
    repository.save_budget_change(change("Groceries", JAN, "300.00"))
    assert len(repository.list_budget_changes()) == 2


def test_a_new_repository_sees_saved_changes(tmp_path: Path) -> None:
    path = tmp_path / "pennytrack.db"
    SqliteExpenseRepository(path).save_budget_change(change("Food", JAN, "10.50"))
    assert SqliteExpenseRepository(path).list_budget_changes() == [
        change("Food", JAN, "10.50")
    ]


def test_custom_categories_round_trip_in_the_order_added(
    repository: SqliteExpenseRepository,
) -> None:
    repository.add_custom_category("Pets")
    repository.add_custom_category("Gym")
    assert repository.list_custom_categories() == ["Pets", "Gym"]


def test_the_database_refuses_a_duplicate_category_name(
    repository: SqliteExpenseRepository,
) -> None:
    repository.add_custom_category("Pets")
    with pytest.raises(StorageError):
        repository.add_custom_category("pets")
    assert repository.list_custom_categories() == ["Pets"]


def test_a_new_database_is_at_the_latest_schema_version(tmp_path: Path) -> None:
    connection = open_database(tmp_path / "new.db")
    try:
        (version,) = connection.execute("PRAGMA user_version").fetchone()
    finally:
        connection.close()
    assert version == len(MIGRATIONS) == 2


def test_a_version_1_database_is_backed_up_and_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    old = open_database(path, MIGRATIONS[:1])
    old.execute(
        "INSERT INTO expenses (date, amount_cents, category, description) "
        "VALUES ('2027-01-15', 1210, 'Food', 'Lunch')"
    )
    old.close()
    repository = SqliteExpenseRepository(path)
    assert repository.list_budget_changes() == []
    assert [e.description for e in repository.list_all()] == ["Lunch"]
    assert (tmp_path / "old.db.v1.bak").exists()
