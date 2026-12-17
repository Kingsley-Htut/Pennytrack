"""Apply a planned CSV import safely (FR-20, ADR 0010, ADR 0015).

The menu command and the web API both use this, so the order of the steps is
written once: refuse a plan with invalid rows, back up the database, then save
every row in one change.
"""

from dataclasses import dataclass
from pathlib import Path

from pennytrack.csv_import import ImportPlan, apply_import
from pennytrack.import_backup import BackupResult, backup_before_import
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
    """Back up the database, then save the planned rows in one change.

    Raises CsvImportError, without backing up or saving anything, when the plan
    has invalid rows. When there is nothing to import, nothing is backed up and
    nothing is saved.
    """
    if not plan.to_import(include_duplicates=include_duplicates):
        return ImportResult((), None)
    backup = backup_before_import(db_path)
    imported = apply_import(repository, plan, include_duplicates=include_duplicates)
    return ImportResult(tuple(imported), backup)
