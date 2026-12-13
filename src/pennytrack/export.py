"""CSV export for PennyTrack expenses."""

import contextlib
import csv
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from pennytrack.models import Expense
from pennytrack.services import sort_expenses
from pennytrack.validation import ValidationError

COLUMNS = ("id", "date", "amount", "category", "description")
DEFAULT_EXPORT_NAME = "pennytrack-export.csv"

# Spreadsheets treat text starting with these characters as a formula.
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


class ExportError(Exception):
    """Raised when expenses cannot be exported."""


class ExportFileExistsError(ExportError):
    """Raised when the target exists and overwriting was not requested."""


def resolve_export_path(raw: str) -> Path:
    """Turn typed text into an export path ending in .csv.

    Surrounding quotes (as pasted from Windows Explorer) are removed and a
    missing extension becomes .csv. Other extensions are rejected, so an export
    can never overwrite the JSON data file.
    """
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    if not text:
        raise ValidationError("File name cannot be empty.")
    path = Path(text).expanduser()
    if path.name in {"", ".", ".."}:
        raise ValidationError("Enter a file name, not just a folder.")
    if not path.suffix:
        return path.with_suffix(".csv")
    if path.suffix.lower() != ".csv":
        raise ValidationError(f"The file name must end in .csv: {text!r}.")
    return path


def _spreadsheet_safe(text: str) -> str:
    """Stop spreadsheets from running text as a formula."""
    if text.startswith(_FORMULA_TRIGGERS):
        return "'" + text
    return text


def export_expenses(
    path: Path | str, expenses: Iterable[Expense], *, overwrite: bool = False
) -> int:
    """Write expenses to a CSV file and return how many were written.

    Rows are ordered by date, then ID number. An existing file is replaced
    only if overwrite is True, and only after the new file was written in full.
    """
    target = Path(path)
    rows = sort_expenses(expenses, "date")

    if target.is_dir():
        raise ExportError(f"{target} is a folder, not a file.")
    if not target.parent.is_dir():
        raise ExportError(f"Folder does not exist: {target.parent}")
    if target.exists() and not overwrite:
        raise ExportFileExistsError(f"{target} already exists.")

    temp_name: str | None = None
    try:
        # Same folder as the target, so os.replace is one atomic swap.
        handle_fd, temp_name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
        )
        # utf-8-sig writes a byte order mark so Excel detects UTF-8.
        # newline="" lets the csv module control line endings (CRLF).
        with os.fdopen(handle_fd, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(COLUMNS)
            for expense in rows:
                writer.writerow(
                    [
                        expense.id,
                        expense.date.isoformat(),
                        str(expense.amount),
                        _spreadsheet_safe(expense.category),
                        _spreadsheet_safe(expense.description),
                    ]
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except OSError as exc:
        raise ExportError(f"Cannot export to {target}: {exc}") from exc
    finally:
        if temp_name is not None:
            with contextlib.suppress(OSError):
                Path(temp_name).unlink(missing_ok=True)
    return len(rows)
