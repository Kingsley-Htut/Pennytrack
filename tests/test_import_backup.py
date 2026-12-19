"""Tests for the database backup made before a CSV import."""

import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from pennytrack.import_backup import backup_before_import, prune_import_backups
from pennytrack.models import NewExpense
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "pennytrack.db"


def make_database(path: Path) -> SqliteExpenseRepository:
    repository = SqliteExpenseRepository(path)
    repository.add(
        NewExpense(
            date=datetime.date(2026, 12, 1),
            amount=Decimal("12.10"),
            category="Food",
            description="Lunch",
        )
    )
    return repository


def backup_names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.glob("*.bak"))


def backup_and_prune(db_path: Path, keep: int) -> tuple[Path, tuple[Path, ...]]:
    """Make a backup, then prune, as a successful import does."""
    backup = backup_before_import(db_path)
    assert backup is not None
    return backup, prune_import_backups(db_path, keep=keep)


def test_a_missing_database_needs_no_backup(tmp_path: Path, db_path: Path) -> None:
    assert backup_before_import(db_path) is None
    assert list(tmp_path.iterdir()) == []


def test_the_backup_is_a_readable_copy(db_path: Path) -> None:
    repository = make_database(db_path)
    backup = backup_before_import(db_path)
    assert backup is not None
    assert backup.name == "pennytrack.db.pre-import-0001.bak"
    assert SqliteExpenseRepository(backup).list_all() == repository.list_all()


def test_numbers_go_up_with_every_backup(tmp_path: Path, db_path: Path) -> None:
    make_database(db_path)
    backup_before_import(db_path)
    backup_before_import(db_path)
    assert backup_names(tmp_path) == [
        "pennytrack.db.pre-import-0001.bak",
        "pennytrack.db.pre-import-0002.bak",
    ]


def test_only_the_newest_backups_are_kept(tmp_path: Path, db_path: Path) -> None:
    make_database(db_path)
    results = [backup_and_prune(db_path, keep=2) for _ in range(4)]
    assert backup_names(tmp_path) == [
        "pennytrack.db.pre-import-0003.bak",
        "pennytrack.db.pre-import-0004.bak",
    ]
    _, removed = results[-1]
    assert removed == (tmp_path / "pennytrack.db.pre-import-0002.bak",)


def test_a_number_is_never_reused_after_pruning(tmp_path: Path, db_path: Path) -> None:
    make_database(db_path)
    backup_and_prune(db_path, keep=1)
    backup_and_prune(db_path, keep=1)
    third, _ = backup_and_prune(db_path, keep=1)
    assert third.name == "pennytrack.db.pre-import-0003.bak"


def test_other_files_are_never_pruned(tmp_path: Path, db_path: Path) -> None:
    make_database(db_path)
    others = [
        "pennytrack.db.v1.bak",
        "pennytrack.db.pre-sqlite.bak",
        "pennytrack.db.pre-import-notes.bak",
        "pennytrack.db.pre-import-0001.bak.txt",
        "other.db.pre-import-0001.bak",
    ]
    for name in others:
        (tmp_path / name).write_text("keep me", encoding="utf-8")
    backup_and_prune(db_path, keep=1)
    backup_and_prune(db_path, keep=1)
    for name in others:
        assert (tmp_path / name).read_text(encoding="utf-8") == "keep me"


def test_a_file_that_is_not_a_database_leaves_no_backup(
    tmp_path: Path, db_path: Path
) -> None:
    db_path.write_text("this is not a database", encoding="utf-8")
    with pytest.raises(StorageError):
        backup_before_import(db_path)
    assert backup_names(tmp_path) == []


def test_keep_must_be_at_least_one(db_path: Path) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        prune_import_backups(db_path, keep=0)
