"""Behaviour every ExpenseRepository implementation must share.

Each test runs once per implementation: the in-memory fake, the JSON
repository, the SQLite repository and the Postgres one. Any new implementation must pass
this same suite unchanged.
"""

import dataclasses
import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import InMemoryRepository

from pennytrack.models import Expense, NewExpense
from pennytrack.repository import ExpenseNotFoundError, ExpenseRepository
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.storage import JsonExpenseRepository


@pytest.fixture(params=["in-memory", "json", "sqlite", "postgres"])
def repository(request: pytest.FixtureRequest, tmp_path: Path) -> ExpenseRepository:
    if request.param == "in-memory":
        return InMemoryRepository()
    if request.param == "sqlite":
        return SqliteExpenseRepository(tmp_path / "expenses.db")
    if request.param == "postgres":
        return request.getfixturevalue("postgres_expenses")
    return JsonExpenseRepository(tmp_path / "expenses.json")


def draft(
    description: str = "Weekly groceries",
    amount: str = "45.90",
    category: str = "Food",
) -> NewExpense:
    return NewExpense(
        date=datetime.date(2026, 12, 10),
        amount=Decimal(amount),
        category=category,
        description=description,
    )


# --- Add and list ---


def test_new_repository_is_empty(repository: ExpenseRepository) -> None:
    assert repository.list_all() == []


def test_add_returns_the_stored_expense_with_the_first_id(
    repository: ExpenseRepository,
) -> None:
    expense = repository.add(draft())
    assert expense == Expense(
        id="EXP-0001",
        date=datetime.date(2026, 12, 10),
        amount=Decimal("45.90"),
        category="Food",
        description="Weekly groceries",
    )
    assert repository.list_all() == [expense]


def test_add_assigns_sequential_ids(repository: ExpenseRepository) -> None:
    ids = [repository.add(draft(f"Item {n}")).id for n in range(3)]
    assert ids == ["EXP-0001", "EXP-0002", "EXP-0003"]


@pytest.mark.parametrize("amount", ["0.01", "12.10", "999999999.99"])
def test_amounts_round_trip_exactly(repository: ExpenseRepository, amount: str) -> None:
    added = repository.add(draft(amount=amount))
    assert repository.get(added.id).amount == Decimal(amount)


def test_text_round_trips_unchanged(repository: ExpenseRepository) -> None:
    text = "Caf\u00e9 '); DROP TABLE expenses;--"
    added = repository.add(draft(description=text))
    assert repository.get(added.id).description == text


def test_list_all_keeps_insertion_order(repository: ExpenseRepository) -> None:
    added = [repository.add(draft(f"Item {n}")) for n in range(3)]
    assert repository.list_all() == added


def test_list_all_returns_a_new_list(repository: ExpenseRepository) -> None:
    expense = repository.add(draft())
    result = repository.list_all()
    result.clear()
    assert repository.list_all() == [expense]


# --- Get ---


def test_get_returns_the_added_expense(repository: ExpenseRepository) -> None:
    repository.add(draft("First"))
    second = repository.add(draft("Second"))
    assert repository.get("EXP-0002") == second


def test_get_unknown_id_raises_not_found(repository: ExpenseRepository) -> None:
    repository.add(draft())
    with pytest.raises(ExpenseNotFoundError, match="EXP-0099"):
        repository.get("EXP-0099")


# --- Update ---


def test_update_replaces_the_expense_and_keeps_its_position(
    repository: ExpenseRepository,
) -> None:
    first = repository.add(draft("First"))
    middle = repository.add(draft("Middle"))
    last = repository.add(draft("Last"))
    changed = dataclasses.replace(
        middle, description="Changed", amount=Decimal("3.75"), category="Transport"
    )
    repository.update(changed)
    assert repository.list_all() == [first, changed, last]
    assert repository.get(middle.id) == changed


def test_update_unknown_id_raises_not_found_and_adds_nothing(
    repository: ExpenseRepository,
) -> None:
    existing = repository.add(draft())
    ghost = dataclasses.replace(existing, id="EXP-0099")
    with pytest.raises(ExpenseNotFoundError, match="EXP-0099"):
        repository.update(ghost)
    assert repository.list_all() == [existing]


# --- Delete ---


def test_delete_removes_only_that_expense_and_returns_it(
    repository: ExpenseRepository,
) -> None:
    first = repository.add(draft("First"))
    second = repository.add(draft("Second"))
    assert repository.delete(first.id) == first
    assert repository.list_all() == [second]


def test_delete_unknown_id_raises_not_found_and_changes_nothing(
    repository: ExpenseRepository,
) -> None:
    existing = repository.add(draft())
    with pytest.raises(ExpenseNotFoundError, match="EXP-0099"):
        repository.delete("EXP-0099")
    assert repository.list_all() == [existing]


def test_ids_are_not_reused_after_deleting_a_middle_expense(
    repository: ExpenseRepository,
) -> None:
    repository.add(draft())
    middle = repository.add(draft())
    repository.add(draft())
    repository.delete(middle.id)
    assert repository.add(draft()).id == "EXP-0004"


# --- add_many ---


def test_add_many_assigns_consecutive_ids_in_order(
    repository: ExpenseRepository,
) -> None:
    existing = repository.add(draft("Existing"))
    added = repository.add_many([draft("A"), draft("B"), draft("C")])
    assert [e.id for e in added] == ["EXP-0002", "EXP-0003", "EXP-0004"]
    assert [e.description for e in added] == ["A", "B", "C"]
    assert repository.list_all() == [existing, *added]


def test_add_many_to_an_empty_repository_starts_at_one(
    repository: ExpenseRepository,
) -> None:
    added = repository.add_many([draft("A")])
    assert [e.id for e in added] == ["EXP-0001"]


def test_add_many_with_nothing_changes_nothing(
    repository: ExpenseRepository,
) -> None:
    assert repository.add_many([]) == []
    assert repository.list_all() == []


def test_add_many_never_reuses_the_id_of_a_deleted_middle_expense(
    repository: ExpenseRepository,
) -> None:
    for number in range(3):
        repository.add(draft(f"Item {number}"))
    repository.delete("EXP-0002")
    added = repository.add_many([draft("A"), draft("B")])
    assert [e.id for e in added] == ["EXP-0004", "EXP-0005"]
