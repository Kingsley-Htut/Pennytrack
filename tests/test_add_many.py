"""add_many beyond the shared contract: ID assignment and failure handling."""

import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import InMemoryRepository

from pennytrack.models import NewExpense, assign_ids
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository


def draft(description: str = "Lunch") -> NewExpense:
    return NewExpense(
        date=datetime.date(2026, 12, 1),
        amount=Decimal("12.10"),
        category="Food",
        description=description,
    )


def test_assign_ids_starts_at_one_when_nothing_exists() -> None:
    added = assign_ids([], [draft("A"), draft("B")])
    assert [e.id for e in added] == ["EXP-0001", "EXP-0002"]


def test_assign_ids_continues_after_the_highest_id_even_with_gaps() -> None:
    added = assign_ids(["EXP-0001", "EXP-0005"], [draft("A"), draft("B")])
    assert [e.id for e in added] == ["EXP-0006", "EXP-0007"]


def test_assign_ids_keeps_the_fields_and_the_order() -> None:
    added = assign_ids([], [draft("A"), draft("B")])
    assert [e.description for e in added] == ["A", "B"]
    assert added[0].amount == Decimal("12.10")


def test_assign_ids_with_nothing_returns_an_empty_list() -> None:
    assert assign_ids(["EXP-0001"], []) == []


def test_in_memory_add_many_saves_nothing_when_the_write_fails() -> None:
    repository = InMemoryRepository()
    repository.add(draft("Existing"))
    repository.fail_on_save = True
    with pytest.raises(StorageError):
        repository.add_many([draft("A"), draft("B")])
    assert [e.description for e in repository.list_all()] == ["Existing"]


def test_sqlite_add_many_saves_nothing_when_one_row_is_rejected(
    tmp_path: Path,
) -> None:
    repository = SqliteExpenseRepository(tmp_path / "expenses.db")
    repository.add(draft("Existing"))
    bad = draft("Bad")
    # Skip the model's validation on purpose, to reach the database CHECK rule.
    object.__setattr__(bad, "description", "")
    with pytest.raises(StorageError):
        repository.add_many([draft("Good"), bad])
    assert [e.description for e in repository.list_all()] == ["Existing"]
