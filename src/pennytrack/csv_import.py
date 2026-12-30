"""CSV import: read a file, check every row and plan the import (ADR 0010).

Where this fits: this is a use-case module. It sits above the repository
interface and below the command line (and, later, the web page). Planning is
pure: it takes text and the stored expenses and returns a plan, so a preview
can never change anything. Saving goes through ExpenseRepository.add_many,
which stores every row or none.

File format: a header row with the columns date, amount, category and
description, in any order and any letter case. An id column, as written by the
export, is allowed and ignored; imported expenses always get new IDs. Dates are
YYYY-MM-DD. Amounts are plain numbers with at most 2 decimal places.
"""

import csv
import io
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pennytrack.models import Expense, NewExpense
from pennytrack.repository import ExpenseRepository
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_plain_text,
)

MAX_IMPORT_BYTES = 5 * 1024 * 1024
REQUIRED_COLUMNS = ("date", "amount", "category", "description")
IGNORED_COLUMNS = ("id",)
MAX_LISTED_ROWS = 50

# The export puts an apostrophe in front of text that starts with one of these,
# so a spreadsheet cannot run it as a formula. Import removes that apostrophe.
_FORMULA_TRIGGERS = ("=", "+", "-", "@")

_DuplicateKey = tuple[object, ...]
# Gets "Category" or "Description" and the text, and raises ValidationError.
CheckText = Callable[[str, str], None]


class CsvImportError(Exception):
    """Raised when a file cannot be imported as a whole.

    Problems with single rows are not raised; they are collected in the plan.
    """


@dataclass(frozen=True)
class ImportRow:
    """One valid row. duplicate_of says why it is a duplicate, if it is."""

    row_number: int
    expense: NewExpense
    duplicate_of: str | None = None


@dataclass(frozen=True)
class RowError:
    """One invalid row. Row 1 is the header, so the first data row is row 2."""

    row_number: int
    message: str


@dataclass(frozen=True)
class ImportPlan:
    """What an import would do. Valid rows are in file order."""

    rows: tuple[ImportRow, ...]
    errors: tuple[RowError, ...]

    @property
    def new_rows(self) -> tuple[ImportRow, ...]:
        """Rows that are not duplicates."""
        return tuple(row for row in self.rows if row.duplicate_of is None)

    @property
    def duplicate_rows(self) -> tuple[ImportRow, ...]:
        """Rows that match a stored expense or an earlier row of the file."""
        return tuple(row for row in self.rows if row.duplicate_of is not None)

    @property
    def row_count(self) -> int:
        """Rows read from the file, valid or not (blank lines excluded)."""
        return len(self.rows) + len(self.errors)

    def to_import(self, *, include_duplicates: bool) -> list[NewExpense]:
        """Return the expenses to save, in file order.

        Any invalid row blocks the whole import, so this raises instead of
        returning part of the file.
        """
        if self.errors:
            raise CsvImportError(
                "The file has rows with errors, so nothing can be imported."
            )
        chosen = self.rows if include_duplicates else self.new_rows
        return [row.expense for row in chosen]


def decode_import_bytes(data: bytes) -> str:
    """Check the size and encoding of file content and return it as text.

    A byte order mark, as Excel writes, is accepted and removed.
    """
    if len(data) > MAX_IMPORT_BYTES:
        raise CsvImportError(
            f"The file is larger than the import limit of {MAX_IMPORT_BYTES:,} bytes."
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvImportError(
            "The file is not UTF-8 text. In Excel, save it as 'CSV UTF-8'."
        ) from None
    if "\x00" in text:
        raise CsvImportError("The file contains NUL characters; it is not a CSV file.")
    return text


def read_import_file(path: Path | str) -> str:
    """Read a CSV file as text, never reading more than the size limit."""
    target = Path(path)
    try:
        if target.is_dir():
            raise CsvImportError(f"{target} is a folder, not a file.")
        with target.open("rb") as handle:
            data = handle.read(MAX_IMPORT_BYTES + 1)
    except FileNotFoundError:
        raise CsvImportError(f"File not found: {target}") from None
    except OSError as exc:
        raise CsvImportError(f"Cannot read {target}: {exc}") from exc
    return decode_import_bytes(data)


def accept_text(field: str, text: str) -> None:
    """Accept any text that the usual rules accept."""


def plan_import(
    text: str, existing: Iterable[Expense], check_text: CheckText = accept_text
) -> ImportPlan:
    """Check every row of the CSV text and return the plan. Nothing is saved.

    A row is a duplicate when its date and amount match and its category and
    description match after trimming, collapsing spaces and ignoring case. It
    is compared with the stored expenses and with earlier rows of the file.
    ``check_text`` may refuse a category or a description for another reason.
    """
    stored: dict[_DuplicateKey, str] = {}
    for expense in existing:
        stored.setdefault(_duplicate_key(expense), expense.id)
    first_seen: dict[_DuplicateKey, int] = {}
    rows: list[ImportRow] = []
    errors: list[RowError] = []

    source = io.StringIO(text.removeprefix("\ufeff"), newline="")
    reader = csv.reader(source, strict=True)
    try:
        header = next(reader, None)
        if header is None:
            raise CsvImportError("The file is empty.")
        positions = _column_positions(header)
        for row_number, cells in enumerate(reader, start=2):
            if not cells:
                continue
            try:
                expense = _parse_row(cells, positions, check_text)
            except ValidationError as exc:
                errors.append(RowError(row_number, str(exc)))
                continue
            key = _duplicate_key(expense)
            duplicate_of: str | None = None
            if key in stored:
                duplicate_of = f"already stored as {stored[key]}"
            elif key in first_seen:
                duplicate_of = f"same as row {first_seen[key]}"
            else:
                first_seen[key] = row_number
            rows.append(ImportRow(row_number, expense, duplicate_of))
    except csv.Error as exc:
        raise CsvImportError(
            f"The file is not valid CSV near line {reader.line_num}: {exc}"
        ) from exc
    return ImportPlan(tuple(rows), tuple(errors))


def apply_import(
    repository: ExpenseRepository,
    plan: ImportPlan,
    *,
    include_duplicates: bool = False,
) -> list[Expense]:
    """Save the planned rows in one change and return them with their new IDs."""
    return repository.add_many(plan.to_import(include_duplicates=include_duplicates))


def format_plan(plan: ImportPlan, *, include_duplicates: bool) -> str:
    """Describe a plan as text: counts first, then errors and duplicates."""
    duplicates = plan.duplicate_rows
    action = "will be imported" if include_duplicates else "skipped"
    lines = [
        f"Rows read: {plan.row_count}",
        f"  New: {len(plan.new_rows)}",
        f"  Duplicates: {len(duplicates)} ({action})",
        f"  Errors: {len(plan.errors)}",
    ]
    if plan.errors:
        lines += ["", "Errors (nothing is imported until every row is fixed):"]
        lines += _limited(f"  Row {e.row_number}: {e.message}" for e in plan.errors)
    if duplicates:
        lines += ["", "Duplicates:"]
        lines += _limited(
            f"  Row {r.row_number}: {r.duplicate_of}: {_describe(r.expense)}"
            for r in duplicates
        )
    if not plan.errors:
        chosen = plan.rows if include_duplicates else plan.new_rows
        total = sum((row.expense.amount for row in chosen), Decimal("0"))
        lines += ["", f"Total to import: {total:.2f}"]
    return "\n".join(lines)


def _column_positions(header: list[str]) -> dict[str, int]:
    names = [cell.strip().casefold() for cell in header]
    allowed = REQUIRED_COLUMNS + IGNORED_COLUMNS
    unknown = [
        cell for cell, name in zip(header, names, strict=True) if name not in allowed
    ]
    if unknown:
        listed = ", ".join(repr(cell) for cell in unknown)
        raise CsvImportError(
            f"Unexpected column(s): {listed}. Expected: "
            f"{', '.join(REQUIRED_COLUMNS)} (and optionally id)."
        )
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise CsvImportError(f"Column listed more than once: {', '.join(repeated)}.")
    missing = [name for name in REQUIRED_COLUMNS if name not in names]
    if missing:
        raise CsvImportError(f"Missing column(s): {', '.join(missing)}.")
    return {name: index for index, name in enumerate(names)}


def _unescape_text(text: str) -> str:
    """Undo the apostrophe that the export adds before formula-like text.

    Known limit: text that really starts with an apostrophe followed by one of
    the trigger characters loses that apostrophe.
    """
    if len(text) > 1 and text[0] == "'" and text[1] in _FORMULA_TRIGGERS:
        return text[1:]
    return text


def _text_field(label: str) -> Callable[[str], str]:
    def parse(value: str) -> str:
        return require_plain_text(_unescape_text(value), label)

    return parse


_FIELD_PARSERS: tuple[tuple[str, Callable[[str], object]], ...] = (
    ("date", parse_date),
    ("amount", parse_amount),
    ("category", _text_field("Category")),
    ("description", _text_field("Description")),
)


def _parse_row(
    cells: list[str], positions: dict[str, int], check_text: CheckText
) -> NewExpense:
    """Validate one row with the same rules as the rest of the app.

    Every problem in the row is reported, not just the first.
    """
    if len(cells) != len(positions):
        raise ValidationError(
            f"Expected {len(positions)} columns but found {len(cells)}."
        )
    values: dict[str, object] = {}
    problems: list[str] = []
    for name, parse in _FIELD_PARSERS:
        try:
            value = parse(cells[positions[name]])
            if isinstance(value, str):
                check_text(name.capitalize(), value)
            values[name] = value
        except ValidationError as exc:
            problems.append(str(exc))
    if problems:
        raise ValidationError(" ".join(problems))
    return NewExpense(**values)  # type: ignore[arg-type]


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


def _duplicate_key(expense: Expense | NewExpense) -> _DuplicateKey:
    return (
        expense.date,
        expense.amount,
        _fold(expense.category),
        _fold(expense.description),
    )


def _shown(text: str, limit: int) -> str:
    """Make text safe and short enough to print on one report line."""
    plain = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return plain if len(plain) <= limit else plain[: limit - 3] + "..."


def _describe(expense: NewExpense) -> str:
    return (
        f"{expense.date.isoformat()} {expense.amount:.2f} "
        f"{_shown(expense.category, 20)} {_shown(expense.description, 40)}"
    )


def _limited(items: Iterable[str]) -> list[str]:
    listed = list(items)
    if len(listed) <= MAX_LISTED_ROWS:
        return listed
    hidden = len(listed) - MAX_LISTED_ROWS
    return [*listed[:MAX_LISTED_ROWS], f"  ... and {hidden} more."]
