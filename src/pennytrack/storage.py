"""JSON persistence for PennyTrack expenses."""

import contextlib
import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from pennytrack.models import Expense, NewExpense, assign_ids, next_expense_id
from pennytrack.repository import StorageError, find_index
from pennytrack.validation import ValidationError, parse_amount, parse_date

SCHEMA_VERSION = 1
_FIELDS = frozenset({"id", "date", "amount", "category", "description"})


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

    Each change loads the whole file and writes it all back. That is simple and
    safe for one local user. load() and save() stay public for the one-time
    migration to SQLite.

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

    def list_all(self) -> list[Expense]:
        """Return all expenses in stored order."""
        return self.load()

    def get(self, expense_id: str) -> Expense:
        """Return one expense, or raise ExpenseNotFoundError."""
        expenses = self.load()
        return expenses[find_index(expenses, expense_id)]

    def add(self, new_expense: NewExpense) -> Expense:
        """Store a new expense under the next free ID and return it."""
        expenses = self.load()
        expense = new_expense.with_id(next_expense_id(e.id for e in expenses))
        self.save([*expenses, expense])
        return expense

    def add_many(self, new_expenses: Iterable[NewExpense]) -> list[Expense]:
        """Store several new expenses with one write; all or none are saved."""
        drafts = list(new_expenses)
        if not drafts:
            return []
        expenses = self.load()
        added = assign_ids((e.id for e in expenses), drafts)
        self.save([*expenses, *added])
        return added

    def update(self, expense: Expense) -> None:
        """Replace the stored expense with the same ID, keeping its place."""
        expenses = self.load()
        expenses[find_index(expenses, expense.id)] = expense
        self.save(expenses)

    def delete(self, expense_id: str) -> Expense:
        """Remove an expense and return it."""
        expenses = self.load()
        removed = expenses.pop(find_index(expenses, expense_id))
        self.save(expenses)
        return removed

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
