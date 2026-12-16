"""Tests for the one-time 1.0 JSON to SQLite migration."""

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.cli import main
from pennytrack.json_migration import format_report, migrate_json_to_sqlite
from pennytrack.migrations import MigrationError, open_database
from pennytrack.models import Expense, NewExpense, format_expense_id
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository, default_database_path
from pennytrack.storage import JsonExpenseRepository


def make_expense(number: int, amount: str = "5.00", description: str = "Lunch"):
    return Expense(
        id=format_expense_id(number),
        date=datetime.date(2026, 12, 10),
        amount=Decimal(amount),
        category="Food",
        description=description,
    )


def make_expenses() -> list[Expense]:
    """Three expenses with a gap in the IDs, as after a delete in 1.0."""
    return [
        make_expense(1, "0.01"),
        make_expense(2, "12.5", "Café"),
        make_expense(5, "1234.00"),
    ]


def raw_document(*amounts: str) -> str:
    records = [
        {
            "id": format_expense_id(number),
            "date": "2026-12-10",
            "amount": amount,
            "category": "Food",
            "description": "Lunch",
        }
        for number, amount in enumerate(amounts, start=1)
    ]
    return json.dumps({"version": 1, "expenses": records})


@pytest.fixture
def json_path(tmp_path: Path) -> Path:
    path = tmp_path / "expenses.json"
    JsonExpenseRepository(path).save(make_expenses())
    return path


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "pennytrack.db"


def test_copies_every_expense_exactly(json_path: Path, db_path: Path) -> None:
    report = migrate_json_to_sqlite(json_path, db_path)

    assert SqliteExpenseRepository(db_path).list_all() == make_expenses()
    assert report.expense_count == 3
    assert report.total == Decimal("1246.51")
    assert report.first_id == "EXP-0001"
    assert report.last_id == "EXP-0005"


def test_next_id_continues_after_the_highest(json_path: Path, db_path: Path) -> None:
    migrate_json_to_sqlite(json_path, db_path)

    created = SqliteExpenseRepository(db_path).add(
        NewExpense(
            date=datetime.date(2026, 12, 11),
            amount=Decimal("1.00"),
            category="Food",
            description="Snack",
        )
    )

    assert created.id == "EXP-0006"


def test_json_file_is_never_changed(json_path: Path, db_path: Path) -> None:
    before = json_path.read_bytes()

    migrate_json_to_sqlite(json_path, db_path)

    assert json_path.read_bytes() == before


def test_json_backup_is_an_exact_copy(json_path: Path, db_path: Path) -> None:
    report = migrate_json_to_sqlite(json_path, db_path)

    assert report.json_backup_path.name == "expenses.json.pre-sqlite.bak"
    assert report.json_backup_path.read_bytes() == json_path.read_bytes()


def test_earlier_backup_is_never_overwritten(json_path: Path, db_path: Path) -> None:
    earlier = json_path.with_name("expenses.json.pre-sqlite.bak")
    earlier.write_bytes(b"old")

    report = migrate_json_to_sqlite(json_path, db_path)

    assert report.json_backup_path.name == "expenses.json.pre-sqlite.bak2"
    assert earlier.read_bytes() == b"old"


def test_second_run_is_refused_and_changes_nothing(
    json_path: Path, db_path: Path
) -> None:
    migrate_json_to_sqlite(json_path, db_path)

    with pytest.raises(MigrationError, match="already contains 3"):
        migrate_json_to_sqlite(json_path, db_path)

    assert len(SqliteExpenseRepository(db_path).list_all()) == 3
    assert not json_path.with_name("expenses.json.pre-sqlite.bak2").exists()


def test_empty_existing_database_is_accepted(json_path: Path, db_path: Path) -> None:
    open_database(db_path).close()

    report = migrate_json_to_sqlite(json_path, db_path)

    assert report.expense_count == 3


def test_missing_json_file(tmp_path: Path, db_path: Path) -> None:
    with pytest.raises(MigrationError, match="no 1.0 data file"):
        migrate_json_to_sqlite(tmp_path / "missing.json", db_path)

    assert not db_path.exists()


def test_corrupt_json_file(tmp_path: Path, db_path: Path) -> None:
    source = tmp_path / "expenses.json"
    source.write_text("{not json", encoding="utf-8")

    with pytest.raises(StorageError):
        migrate_json_to_sqlite(source, db_path)

    assert not db_path.exists()
    assert not list(tmp_path.glob("*.pre-sqlite.bak*"))


def test_duplicate_ids_are_refused(tmp_path: Path, db_path: Path) -> None:
    record = {
        "id": "EXP-0001",
        "date": "2026-12-10",
        "amount": "5.00",
        "category": "Food",
        "description": "Lunch",
    }
    source = tmp_path / "expenses.json"
    source.write_text(
        json.dumps({"version": 1, "expenses": [record, record]}), encoding="utf-8"
    )

    with pytest.raises(StorageError):
        migrate_json_to_sqlite(source, db_path)

    assert not db_path.exists()


def test_amount_with_three_decimals_is_refused(tmp_path: Path, db_path: Path) -> None:
    source = tmp_path / "expenses.json"
    source.write_text(raw_document("1.005"), encoding="utf-8")

    with pytest.raises(StorageError):
        migrate_json_to_sqlite(source, db_path)

    assert not db_path.exists()


def test_bad_row_changes_nothing(tmp_path: Path, db_path: Path) -> None:
    source = tmp_path / "expenses.json"
    source.write_text(raw_document("5.00", "1000000000.00"), encoding="utf-8")
    open_database(db_path).close()

    with pytest.raises(StorageError):
        migrate_json_to_sqlite(source, db_path)

    assert SqliteExpenseRepository(db_path).list_all() == []
    assert not list(tmp_path.glob("*.pre-sqlite.bak*"))


def test_same_file_for_both_is_refused(json_path: Path) -> None:
    with pytest.raises(MigrationError, match="different files"):
        migrate_json_to_sqlite(json_path, json_path)


def test_report_text(json_path: Path, db_path: Path) -> None:
    text = format_report(migrate_json_to_sqlite(json_path, db_path))

    assert "Migration complete" in text
    assert "1246.51" in text
    assert "EXP-0001 to EXP-0005" in text
    assert str(db_path) in text


def test_default_database_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert default_database_path() == tmp_path / ".pennytrack" / "pennytrack.db"


def test_cli_migrate_json(
    json_path: Path, db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["migrate-json", "--json-file", str(json_path), "--db-file", str(db_path)]
    )

    assert code == 0
    assert "Migration complete" in capsys.readouterr().out
    assert len(SqliteExpenseRepository(db_path).list_all()) == 3


def test_cli_reports_errors(
    tmp_path: Path, db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "migrate-json",
            "--json-file",
            str(tmp_path / "missing.json"),
            "--db-file",
            str(db_path),
        ]
    )

    assert code == 1
    assert "no 1.0 data file" in capsys.readouterr().err
