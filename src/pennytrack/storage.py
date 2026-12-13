"""JSON persistence for PennyTrack expenses."""

import contextlib
import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from pennytrack.models import Expense
from pennytrack.validation import ValidationError, parse_amount, parse_date

SCHEMA_VERSION = 1
_FIELDS = frozenset({"id", "date", "amount", "category", "description"})


class StorageError(Exception):
    """Raised when expenses cannot be read from or written to storage."""


def default_data_path() -> Path:
    """Return the default data file: ~/.pennytrack/expenses.json."""
    return Path.home() / ".pennytrack" / "expenses.json"


def expense_to_dict(expense: Expense) -> dict[str, str]:
    """Convert an Expense to a JSON-friendly dict (amount as a string)."""
    return {
        "id": expense.id,
        "date": expense.date.isoformat(),
        "amount": str(expense.amount),
        "category": expense.category,
        "description": expense.description,
    }


def expense_from_dict(data: object) -> Expense:
    """Build a validated Expense from a stored record.

    Raises ValidationError if the record is malformed. Unknown or missing
    fields are rejected rather than ignored.
    """
    if not isinstance(data, dict):
        raise ValidationError("Record must be a JSON object.")
    missing = _FIELDS - data.keys()
    if missing:
        raise ValidationError(f"Missing fields: {', '.join(sorted(missing))}.")
    unexpected = data.keys() - _FIELDS
    if unexpected:
        raise ValidationError(f"Unexpected fields: {', '.join(sorted(unexpected))}.")
    return Expense(
        id=data["id"],
        date=parse_date(data["date"]),
        amount=parse_amount(data["amount"]),
        category=data["category"],
        description=data["description"],
    )


class JsonExpenseRepository:
    """Stores expenses in a single JSON file.

    Loading is strict: a corrupt file raises StorageError instead of being
    partly loaded, so a later save can never overwrite data we failed to read.
    """

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = default_data_path() if path is None else Path(path)

    @property
    def path(self) -> Path:
        """The location of the JSON data file."""
        return self._path

    def load(self) -> list[Expense]:
        """Return all stored expenses; a missing file means no expenses."""
        try:
            # utf-8-sig also accepts a BOM, which some Windows editors add.
            text = self._path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as exc:
            raise StorageError(f"Cannot read {self._path}: {exc}") from exc

        try:
            document = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StorageError(f"{self._path} is not valid JSON: {exc}") from exc
        return self._parse_document(document)

    def save(self, expenses: Iterable[Expense]) -> None:
        """Write all expenses, replacing the file only if the write succeeds."""
        records = [expense_to_dict(expense) for expense in expenses]
        ids = [record["id"] for record in records]
        if len(ids) != len(set(ids)):
            raise StorageError("Cannot save: duplicate expense IDs.")

        document = {"version": SCHEMA_VERSION, "expenses": records}
        payload = json.dumps(document, indent=2, ensure_ascii=False) + "\n"

        temp_name: str | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # The temp file must live in the same folder as the target so that
            # os.replace is a single atomic swap on the same filesystem.
            handle_fd, temp_name = tempfile.mkstemp(
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
            )
            with os.fdopen(handle_fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self._path)
        except OSError as exc:
            raise StorageError(f"Cannot save to {self._path}: {exc}") from exc
        finally:
            if temp_name is not None:
                with contextlib.suppress(OSError):
                    Path(temp_name).unlink(missing_ok=True)

    def _parse_document(self, document: object) -> list[Expense]:
        if not isinstance(document, dict):
            raise StorageError(f"{self._path}: expected a JSON object at the top.")
        version = document.get("version")
        if version != SCHEMA_VERSION:
            raise StorageError(f"{self._path}: unsupported data version {version!r}.")
        records = document.get("expenses")
        if not isinstance(records, list):
            raise StorageError(f"{self._path}: 'expenses' must be a list.")

        expenses: list[Expense] = []
        seen_ids: set[str] = set()
        for index, record in enumerate(records, start=1):
            try:
                expense = expense_from_dict(record)
            except ValidationError as exc:
                raise StorageError(
                    f"{self._path}: record {index} is invalid: {exc}"
                ) from exc
            if expense.id in seen_ids:
                raise StorageError(
                    f"{self._path}: record {index} has a duplicate ID: {expense.id}."
                )
            seen_ids.add(expense.id)
            expenses.append(expense)
        return expenses
