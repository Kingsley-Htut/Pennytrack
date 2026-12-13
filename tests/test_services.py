import dataclasses
import datetime
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.models import Expense
from pennytrack.services import (
    DEFAULT_CATEGORIES,
    ExpenseNotFoundError,
    ExpenseService,
)
from pennytrack.storage import JsonExpenseRepository, StorageError
from pennytrack.validation import ValidationError


class InMemoryRepository:
    """A test double that satisfies the ExpenseRepository protocol."""

    def __init__(self) -> None:
        self.expenses: list[Expense] = []
        self.fail_on_save = False
        self.save_calls = 0

    def load(self) -> list[Expense]:
        return list(self.expenses)

    def save(self, expenses: Iterable[Expense]) -> None:
        if self.fail_on_save:
            raise StorageError("disk full")
        self.expenses = list(expenses)
        self.save_calls += 1


@pytest.fixture
def repo() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def service(repo: InMemoryRepository) -> ExpenseService:
    return ExpenseService(repo)


def add_sample(
    service: ExpenseService,
    description: str = "Weekly groceries",
    amount: str = "45.90",
    category: str = "Food",
) -> Expense:
    return service.add_expense(
        datetime.date(2026, 12, 10), Decimal(amount), category, description
    )


# --- Add ---


def test_first_expense_gets_first_id_and_is_saved(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    expense = add_sample(service)
    assert expense.id == "EXP-0001"
    assert expense.amount == Decimal("45.90")
    assert repo.expenses == [expense]


def test_ids_increase_sequentially(service: ExpenseService) -> None:
    ids = [add_sample(service).id for _ in range(3)]
    assert ids == ["EXP-0001", "EXP-0002", "EXP-0003"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount": Decimal("0")},
        {"amount": Decimal("-1.00")},
        {"amount": Decimal("1.005")},
        {"amount": 45.9},
        {"category": "   "},
        {"description": ""},
        {"expense_date": "2026-12-10"},
    ],
)
def test_add_rejects_invalid_input_and_saves_nothing(
    service: ExpenseService,
    repo: InMemoryRepository,
    overrides: dict[str, object],
) -> None:
    fields: dict[str, object] = {
        "expense_date": datetime.date(2026, 12, 10),
        "amount": Decimal("5.00"),
        "category": "Food",
        "description": "Lunch",
    }
    fields.update(overrides)
    with pytest.raises(ValidationError):
        service.add_expense(**fields)  # type: ignore[arg-type]
    assert repo.expenses == []
    assert repo.save_calls == 0


def test_add_with_failing_save_raises_and_stores_nothing(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    repo.fail_on_save = True
    with pytest.raises(StorageError):
        add_sample(service)
    assert repo.expenses == []


def test_ids_are_not_reused_after_deleting_a_middle_expense(
    service: ExpenseService,
) -> None:
    add_sample(service)
    middle = add_sample(service)
    add_sample(service)
    service.delete_expense(middle.id)
    assert add_sample(service).id == "EXP-0004"


def test_id_of_the_newest_expense_is_reused_after_deletion(
    service: ExpenseService,
) -> None:
    # Documents a known v1.0 limitation: IDs are "highest existing + 1".
    add_sample(service)
    newest = add_sample(service)
    service.delete_expense(newest.id)
    assert add_sample(service).id == newest.id


# --- Get and list ---


def test_get_returns_the_matching_expense(service: ExpenseService) -> None:
    add_sample(service)
    second = add_sample(service, "Coffee", "3.50")
    assert service.get_expense("EXP-0002") == second


def test_get_ignores_surrounding_whitespace(service: ExpenseService) -> None:
    first = add_sample(service)
    assert service.get_expense("  EXP-0001 ") == first


def test_get_unknown_id_raises_not_found(service: ExpenseService) -> None:
    add_sample(service)
    with pytest.raises(ExpenseNotFoundError, match="EXP-0099"):
        service.get_expense("EXP-0099")


def test_get_malformed_id_raises_validation_error(service: ExpenseService) -> None:
    with pytest.raises(ValidationError):
        service.get_expense("banana")


def test_list_is_empty_for_new_service(service: ExpenseService) -> None:
    assert service.list_expenses() == []


def test_list_keeps_stored_order(service: ExpenseService) -> None:
    added = [add_sample(service, f"Item {n}") for n in range(3)]
    assert service.list_expenses() == added


def test_changing_returned_list_does_not_change_stored_data(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    add_sample(service)
    result = service.list_expenses()
    result.clear()
    assert len(repo.expenses) == 1
    assert len(service.list_expenses()) == 1


# --- Update ---


def test_update_changes_only_the_given_field(service: ExpenseService) -> None:
    original = add_sample(service)
    updated = service.update_expense(original.id, category="Transport")
    assert updated == dataclasses.replace(original, category="Transport")


def test_update_can_change_several_fields_at_once(service: ExpenseService) -> None:
    original = add_sample(service)
    updated = service.update_expense(
        original.id,
        expense_date=datetime.date(2026, 1, 1),
        amount=Decimal("9.5"),
        description="  Bus pass ",
    )
    assert updated.date == datetime.date(2026, 1, 1)
    assert updated.amount == Decimal("9.50")
    assert updated.description == "Bus pass"
    assert updated.id == original.id


def test_update_keeps_position_and_persists(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    add_sample(service)
    middle = add_sample(service, "Coffee", "3.50")
    add_sample(service)
    updated = service.update_expense(middle.id, description="Flat white")
    assert [e.id for e in repo.expenses] == ["EXP-0001", "EXP-0002", "EXP-0003"]
    assert repo.expenses[1] == updated
    assert service.get_expense(middle.id) == updated


def test_update_with_nothing_to_change_is_rejected(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    expense = add_sample(service)
    with pytest.raises(ValidationError, match="Nothing to update"):
        service.update_expense(expense.id)
    assert repo.expenses == [expense]


def test_update_unknown_id_raises_not_found(service: ExpenseService) -> None:
    with pytest.raises(ExpenseNotFoundError):
        service.update_expense("EXP-0001", category="Food")


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": Decimal("0")},
        {"amount": Decimal("-5")},
        {"amount": 12.5},
        {"category": "  "},
        {"description": ""},
    ],
)
def test_invalid_update_leaves_stored_expense_unchanged(
    service: ExpenseService,
    repo: InMemoryRepository,
    changes: dict[str, object],
) -> None:
    original = add_sample(service)
    with pytest.raises(ValidationError):
        service.update_expense(original.id, **changes)  # type: ignore[arg-type]
    assert repo.expenses == [original]


def test_update_with_failing_save_keeps_stored_expense(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    original = add_sample(service)
    repo.fail_on_save = True
    with pytest.raises(StorageError):
        service.update_expense(original.id, category="Travel")
    assert repo.expenses == [original]


# --- Delete ---


def test_delete_removes_only_that_expense_and_returns_it(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    first = add_sample(service)
    second = add_sample(service, "Coffee", "3.50")
    removed = service.delete_expense(first.id)
    assert removed == first
    assert repo.expenses == [second]


def test_delete_unknown_id_raises_not_found_and_changes_nothing(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    expense = add_sample(service)
    with pytest.raises(ExpenseNotFoundError):
        service.delete_expense("EXP-0099")
    assert repo.expenses == [expense]


def test_delete_malformed_id_raises_validation_error(service: ExpenseService) -> None:
    with pytest.raises(ValidationError):
        service.delete_expense("")


def test_delete_with_failing_save_keeps_the_expense(
    service: ExpenseService, repo: InMemoryRepository
) -> None:
    expense = add_sample(service)
    repo.fail_on_save = True
    with pytest.raises(StorageError):
        service.delete_expense(expense.id)
    assert repo.expenses == [expense]


# --- Categories ---


def test_categories_default_to_the_built_in_list(service: ExpenseService) -> None:
    assert service.list_categories() == sorted(DEFAULT_CATEGORIES)


def test_categories_include_custom_ones_once_each(service: ExpenseService) -> None:
    add_sample(service, category="Pets")
    add_sample(service, category="Pets")
    add_sample(service, category="Food")
    categories = service.list_categories()
    assert categories.count("Pets") == 1
    assert categories.count("Food") == 1
    assert categories == sorted(categories, key=str.casefold)


def test_custom_category_disappears_when_no_expense_uses_it(
    service: ExpenseService,
) -> None:
    pet = add_sample(service, category="Pets")
    service.delete_expense(pet.id)
    assert "Pets" not in service.list_categories()


# --- Integration with the real JSON repository ---


def test_changes_survive_recreating_the_service(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    first_run = ExpenseService(JsonExpenseRepository(path))
    groceries = add_sample(first_run)
    coffee = add_sample(first_run, "Coffee", "3.50")
    first_run.update_expense(groceries.id, description="Big shop")
    first_run.delete_expense(coffee.id)

    second_run = ExpenseService(JsonExpenseRepository(path))
    assert [e.description for e in second_run.list_expenses()] == ["Big shop"]
    assert second_run.get_expense(groceries.id).amount == Decimal("45.90")


def test_add_never_overwrites_a_corrupt_file(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    path.write_text("{ broken", encoding="utf-8")
    service = ExpenseService(JsonExpenseRepository(path))
    with pytest.raises(StorageError):
        add_sample(service)
    assert path.read_text(encoding="utf-8") == "{ broken"
