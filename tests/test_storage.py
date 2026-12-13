import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.models import Expense
from pennytrack.storage import (
    SCHEMA_VERSION,
    JsonExpenseRepository,
    StorageError,
    default_data_path,
    expense_from_dict,
    expense_to_dict,
)
from pennytrack.validation import ValidationError


def make_expense(
    expense_id: str = "EXP-0001",
    amount: str = "45.90",
    description: str = "Weekly groceries",
) -> Expense:
    return Expense(
        id=expense_id,
        date=date(2026, 12, 10),
        amount=Decimal(amount),
        category="Food",
        description=description,
    )


def valid_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "id": "EXP-0001",
        "date": "2026-12-10",
        "amount": "45.90",
        "category": "Food",
        "description": "Weekly groceries",
    }
    record.update(overrides)
    return record


def write_document(
    path: Path, records: list[object], version: object = SCHEMA_VERSION
) -> None:
    document = {"version": version, "expenses": records}
    path.write_text(json.dumps(document), encoding="utf-8")


# --- Location and missing files ---


def test_default_data_path_is_in_home_directory() -> None:
    assert default_data_path() == Path.home() / ".pennytrack" / "expenses.json"


def test_repository_uses_default_path_when_none_given() -> None:
    assert JsonExpenseRepository().path == default_data_path()


def test_missing_file_loads_as_empty_and_is_not_created(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    assert JsonExpenseRepository(path).load() == []
    assert not path.exists()


# --- Round trips ---


def test_save_then_load_round_trip(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    expenses = [make_expense(), make_expense("EXP-0002", "3.50", "Coffee")]
    repo.save(expenses)
    assert repo.load() == expenses


def test_round_trip_preserves_order(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    expenses = [make_expense("EXP-0003"), make_expense("EXP-0001")]
    repo.save(expenses)
    assert [e.id for e in repo.load()] == ["EXP-0003", "EXP-0001"]


def test_round_trip_of_empty_list(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([])
    assert repo.load() == []


def test_decimal_amounts_stay_exact(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([make_expense(f"EXP-000{i}", "0.10") for i in (1, 2, 3)])
    total = sum((e.amount for e in repo.load()), Decimal("0"))
    assert total == Decimal("0.30")


def test_non_ascii_text_round_trips_unescaped(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    repo = JsonExpenseRepository(path)
    repo.save([make_expense(description="Caf\u00e9")])
    assert repo.load()[0].description == "Caf\u00e9"
    assert "Caf\u00e9" in path.read_text(encoding="utf-8")


def test_save_replaces_previous_contents(tmp_path: Path) -> None:
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.save([make_expense("EXP-0001"), make_expense("EXP-0002")])
    repo.save([make_expense("EXP-0002")])
    assert [e.id for e in repo.load()] == ["EXP-0002"]


def test_save_creates_missing_parent_directories(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "folder" / "expenses.json"
    JsonExpenseRepository(path).save([make_expense()])
    assert path.exists()


def test_saved_file_has_expected_shape(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    JsonExpenseRepository(path).save([make_expense()])
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": SCHEMA_VERSION,
        "expenses": [valid_record()],
    }


def test_load_accepts_utf8_bom(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    document = {"version": SCHEMA_VERSION, "expenses": [valid_record()]}
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(document).encode("utf-8"))
    assert JsonExpenseRepository(path).load() == [make_expense()]


# --- Record conversion ---


def test_expense_dict_conversion_round_trip() -> None:
    expense = make_expense()
    assert expense_from_dict(expense_to_dict(expense)) == expense


def test_expense_to_dict_stores_amount_as_string() -> None:
    assert expense_to_dict(make_expense())["amount"] == "45.90"


def test_expense_from_dict_rejects_non_objects() -> None:
    with pytest.raises(ValidationError):
        expense_from_dict(["EXP-0001"])


# --- Corrupt or malformed files ---


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "{",
        "[]",
        "null",
        '{"version": 1}',
        '{"expenses": []}',
        '{"version": 2, "expenses": []}',
        '{"version": 1, "expenses": {}}',
    ],
)
def test_load_rejects_malformed_documents(tmp_path: Path, content: str) -> None:
    path = tmp_path / "expenses.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(StorageError):
        JsonExpenseRepository(path).load()


def test_load_rejects_non_utf8_bytes(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    path.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(StorageError):
        JsonExpenseRepository(path).load()


@pytest.mark.parametrize(
    "record",
    [
        valid_record(date="2026-02-30"),
        valid_record(date="10/12/2026"),
        valid_record(amount="-1.00"),
        valid_record(amount="0"),
        valid_record(amount="1.005"),
        valid_record(amount=45.9),
        valid_record(amount=45),
        valid_record(amount="1000000000.00"),
        valid_record(id="bad"),
        valid_record(category="  "),
        valid_record(description=None),
        "not an object",
        ["EXP-0001"],
        {"id": "EXP-0001"},
        {**valid_record(), "notes": "extra"},
    ],
)
def test_load_rejects_invalid_records(tmp_path: Path, record: object) -> None:
    path = tmp_path / "expenses.json"
    write_document(path, [record])
    with pytest.raises(StorageError, match="record 1"):
        JsonExpenseRepository(path).load()


def test_load_reports_which_record_is_bad(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    write_document(path, [valid_record(), valid_record(id="EXP-0002", amount="x")])
    with pytest.raises(StorageError, match="record 2"):
        JsonExpenseRepository(path).load()


def test_load_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    write_document(path, [valid_record(), valid_record()])
    with pytest.raises(StorageError, match="duplicate ID"):
        JsonExpenseRepository(path).load()


def test_load_never_modifies_a_corrupt_file(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    path.write_text("{ broken", encoding="utf-8")
    with pytest.raises(StorageError):
        JsonExpenseRepository(path).load()
    assert path.read_text(encoding="utf-8") == "{ broken"


def test_load_reports_unreadable_path(tmp_path: Path) -> None:
    # A directory cannot be read as a file.
    with pytest.raises(StorageError):
        JsonExpenseRepository(tmp_path).load()


# --- Failure paths when saving ---


def test_save_rejects_duplicate_ids_and_keeps_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "expenses.json"
    repo = JsonExpenseRepository(path)
    repo.save([make_expense()])
    original = path.read_text(encoding="utf-8")
    with pytest.raises(StorageError, match="duplicate expense IDs"):
        repo.save([make_expense(), make_expense()])
    assert path.read_text(encoding="utf-8") == original


def test_failed_write_keeps_original_and_leaves_no_temp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "expenses.json"
    repo = JsonExpenseRepository(path)
    repo.save([make_expense()])
    original = path.read_text(encoding="utf-8")

    def broken_replace(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("pennytrack.storage.os.replace", broken_replace)
    with pytest.raises(StorageError, match="disk full"):
        repo.save([make_expense(), make_expense("EXP-0002")])

    assert path.read_text(encoding="utf-8") == original
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.json"]


def test_successful_save_leaves_no_temp_files(tmp_path: Path) -> None:
    JsonExpenseRepository(tmp_path / "expenses.json").save([make_expense()])
    assert [p.name for p in tmp_path.iterdir()] == ["expenses.json"]


def test_save_reports_unwritable_location(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("I am a file, not a folder", encoding="utf-8")
    repo = JsonExpenseRepository(blocker / "expenses.json")
    with pytest.raises(StorageError):
        repo.save([make_expense()])
