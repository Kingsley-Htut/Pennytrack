"""Tests for applying a planned CSV import (ADR 0015)."""

from pathlib import Path

import pytest

from pennytrack.csv_import import CsvImportError, plan_import
from pennytrack.import_service import run_import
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
