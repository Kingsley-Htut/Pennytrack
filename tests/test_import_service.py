"""Tests for applying a planned CSV import (ADR 0015)."""

from collections.abc import Iterable
from pathlib import Path

import pytest

from pennytrack.csv_import import CsvImportError, plan_import
from pennytrack.import_service import run_import
from pennytrack.models import Expense, NewExpense
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository

CSV = (
    "date,amount,category,description\n"
    "2026-12-01,4.50,Food,Coffee\n"
    "2026-12-02,9.00,Transport,Bus\n"
)


def open_repository(tmp_path: Path) -> SqliteExpenseRepository:
    repository = SqliteExpenseRepository(tmp_path / "test.db")
    repository.list_all()
    return repository


def import_backups(tmp_path: Path) -> list[Path]:
    return sorted(tmp_path.glob("*.pre-import-*.bak"))


def test_run_import_backs_up_then_saves(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    plan = plan_import(CSV, repository.list_all())
    result = run_import(
        repository, tmp_path / "test.db", plan, include_duplicates=False
    )
    assert [expense.id for expense in result.imported] == ["EXP-0001", "EXP-0002"]
    assert result.backup is not None
    assert result.backup.path.exists()
    assert len(repository.list_all()) == 2


def test_plan_with_errors_saves_and_backs_up_nothing(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    plan = plan_import(CSV + "2026-13-01,1.00,Food,Bad date\n", [])
    with pytest.raises(CsvImportError):
        run_import(repository, tmp_path / "test.db", plan, include_duplicates=False)
    assert repository.list_all() == []
    assert import_backups(tmp_path) == []


def test_nothing_to_import_makes_no_backup(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    db_path = tmp_path / "test.db"
    run_import(repository, db_path, plan_import(CSV, []), include_duplicates=False)
    again = plan_import(CSV, repository.list_all())
    result = run_import(repository, db_path, again, include_duplicates=False)
    assert (result.imported, result.backup) == ((), None)
    assert len(import_backups(tmp_path)) == 1


def one_row(number: int) -> str:
    """A CSV file with one expense that no earlier call has used."""
    return (
        f"date,amount,category,description\n2026-12-01,{number}.00,Food,Row {number}\n"
    )


def import_once(repository: SqliteExpenseRepository, db_path: Path, number: int):
    plan = plan_import(one_row(number), repository.list_all())
    return run_import(repository, db_path, plan, include_duplicates=False)


class FailingSaves(SqliteExpenseRepository):
    """A real database whose saves fail, as on a locked or full disk."""

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        raise StorageError("PennyTrack cannot save changes (synthetic failure).")


def test_old_backups_are_pruned_only_after_a_successful_save(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    db_path = tmp_path / "test.db"
    results = [import_once(repository, db_path, number) for number in range(1, 7)]
    assert [path.name for path in import_backups(tmp_path)] == [
        f"test.db.pre-import-{number:04d}.bak" for number in range(2, 7)
    ]
    last = results[-1].backup
    assert last is not None
    assert last.path.name == "test.db.pre-import-0006.bak"
    assert last.removed == (tmp_path / "test.db.pre-import-0001.bak",)


def test_a_failed_save_leaves_the_backups_as_they_were(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    db_path = tmp_path / "test.db"
    for number in range(1, 6):
        import_once(repository, db_path, number)
    before = import_backups(tmp_path)
    assert len(before) == 5
    failing = FailingSaves(db_path)
    with pytest.raises(StorageError, match="cannot save"):
        import_once(failing, db_path, 6)
    assert import_backups(tmp_path) == before
    assert len(repository.list_all()) == 5


def test_a_failed_save_leaves_no_gap_in_the_backup_numbers(tmp_path: Path) -> None:
    repository = open_repository(tmp_path)
    db_path = tmp_path / "test.db"
    import_once(repository, db_path, 1)
    with pytest.raises(StorageError):
        import_once(FailingSaves(db_path), db_path, 2)
    result = import_once(repository, db_path, 3)
    assert result.backup is not None
    assert result.backup.path.name == "test.db.pre-import-0002.bak"
