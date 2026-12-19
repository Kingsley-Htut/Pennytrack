"""Apply a planned CSV import safely (FR-20, ADR 0010, ADR 0015).

The menu command, the Import / Export page and the web API all use this, so
the order of the steps is written once: refuse a plan with invalid rows, back
up the database, save every row in one change, and only then prune old
backups. If the save fails, the new backup is removed again (issue #46).
"""

from dataclasses import dataclass
from pathlib import Path

from pennytrack.csv_import import ImportPlan, apply_import
from pennytrack.import_backup import (
    BackupResult,
    backup_before_import,
    discard_import_backup,
    prune_import_backups,
)
from pennytrack.models import Expense
from pennytrack.repository import ExpenseRepository


@dataclass(frozen=True)
class ImportResult:
    """What an import saved, and the backup made first (None if none was made)."""

    imported: tuple[Expense, ...]
    backup: BackupResult | None


def run_import(
    repository: ExpenseRepository,
    db_path: Path | str,
    plan: ImportPlan,
    *,
    include_duplicates: bool,
) -> ImportResult:
    """Back up the database, save the planned rows in one change, then prune.

    Raises CsvImportError, without backing up or saving anything, when the plan
    has invalid rows. When there is nothing to import, nothing is backed up and
    nothing is saved.
    """
    if not plan.to_import(include_duplicates=include_duplicates):
        return ImportResult((), None)
    backup = backup_before_import(db_path)
    try:
        imported = apply_import(repository, plan, include_duplicates=include_duplicates)
    except BaseException:
        if backup is not None:
            discard_import_backup(backup)
        raise
    if backup is None:
        return ImportResult(tuple(imported), None)
    removed = prune_import_backups(db_path)
    return ImportResult(tuple(imported), BackupResult(backup, removed))
