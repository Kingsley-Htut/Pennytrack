"""Read a complete export that somebody uploads (FR-55, ADR 0044).

The file is not trusted, even if PennyTrack made it: anybody can change a text
file. Every value is checked again, and one problem refuses the whole file. This
module only reads. ``PostgresStorage.import_everything()`` saves.
"""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypeVar

from pennytrack.budgets import BudgetChange, Month
from pennytrack.complete_export import FORMAT, FORMAT_VERSION
from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.models import Expense, format_expense_id, parse_expense_id
from pennytrack.settings_service import CURRENCY_SYMBOL, parse_currency_symbol
from pennytrack.validation import ValidationError, parse_amount, parse_date
from pennytrack_hosted.limits import (
    MAX_BUDGET_CHANGES,
    MAX_CATEGORY,
    MAX_CUSTOM_CATEGORIES,
    MAX_DESCRIPTION,
    MAX_EXPENSES,
)

T = TypeVar("T")

MOST_PROBLEMS = 50
# Numbers go up by one from the highest. No real file comes near this, and a
# higher one could leave no number for the next expense.
MAX_NUMBER = 999_999_999
_AMOUNT = re.compile(r"[0-9]{1,9}\.[0-9]{2}")

NOT_OURS = 'This is not a file that "Download everything" made.'
DAMAGED = "This file is damaged or was changed. Download everything again."
TOO_NEW = (
    "A newer PennyTrack made this file, and this one cannot read it. Nothing is "
    "wrong with the file."
)
TOO_LARGE = f"The file is larger than the import limit of {MAX_IMPORT_BYTES:,} bytes."

_PARTS = {"format", "version", "made_by", "made_at", "summary", "settings"}
_PARTS |= {"custom_categories", "budget_changes", "expenses"}
_SUMMARY = {"expenses", "total", "budget_changes", "custom_categories"}
_EXPENSE = {"id", "date", "amount", "category", "description"}
_BUDGET = {"category", "from", "amount"}


class ImportRefusedError(Exception):
    """The file cannot be imported. ``problems`` says what to correct in it."""

    def __init__(self, message: str, problems: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.problems = tuple(problems)


@dataclass(frozen=True)
class Everything:
    """What a complete export holds, checked."""

    expenses: tuple[Expense, ...]
    budget_changes: tuple[BudgetChange, ...]
    custom_categories: tuple[str, ...]
    currency_symbol: str
    # How many NUL characters were taken out. Postgres cannot store them.
    hidden_characters: int
    # Categories that differ from an earlier one only in upper and lower case.
    combined_categories: tuple[str, ...]

    @property
    def total(self) -> Decimal:
        """Return the exact total of every expense."""
        return sum((expense.amount for expense in self.expenses), Decimal("0.00"))


def decode(content: bytes) -> str:
    """Return the file as text, or refuse it."""
    if len(content) > MAX_IMPORT_BYTES:
        raise ImportRefusedError(TOO_LARGE)
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportRefusedError(NOT_OURS) from None


def read_everything(text: str) -> Everything:
    """Check every part of a complete export, or refuse it."""
    document = _load(text)
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ImportRefusedError(NOT_OURS)
    version = document.get("version")
    if type(version) is not int or version < 1:
        raise ImportRefusedError(DAMAGED)
    if version > FORMAT_VERSION:
        raise ImportRefusedError(TOO_NEW)
    # The account is somebody's name on the file, not something to import.
    if document.keys() - {"account"} != _PARTS:
        raise ImportRefusedError(DAMAGED)
    return _Reader(document).read()


def _load(text: str) -> object:
    try:
        return json.loads(
            text, object_pairs_hook=_no_repeats, parse_constant=_no_constant
        )
    # A file can also be nested too deeply, or hold a number that is too long.
    except (ValueError, RecursionError):
        raise ImportRefusedError(NOT_OURS) from None


def _no_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Refuse a name that comes twice: programs differ in which one they take."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("A name comes twice.")
    return found


def _no_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON.")


class _Reader:
    """Reads one file, and collects what is wrong with it."""

    def __init__(self, document: Mapping[str, Any]) -> None:
        self._document = document
        self._problems: list[str] = []
        self._hidden = 0

    def read(self) -> Everything:
        expenses = self._list("expenses", MAX_EXPENSES)
        budgets = self._list("budget_changes", MAX_BUDGET_CHANGES)
        names = self._list("custom_categories", MAX_CUSTOM_CATEGORIES)
        read_expenses = self._each(expenses, self._expense)
        read_budgets = self._each(budgets, self._budget_change)
        read_names = self._each(names, self._custom_category)
        symbol = self._currency_symbol()
        if self._problems:
            raise ImportRefusedError(
                "Nothing can be imported until this is corrected in PennyTrack. "
                "Then download everything again.",
                self._problems,
            )
        self._check_repeats(read_expenses, read_budgets)
        kept, combined = _combine(read_names)
        everything = Everything(
            tuple(sorted(read_expenses, key=lambda e: parse_expense_id(e.id))),
            tuple(read_budgets),
            kept,
            symbol,
            self._hidden,
            combined,
        )
        self._check_summary(everything, len(names))
        return everything

    def _list(self, name: str, most: int) -> list[Any]:
        items = self._document[name]
        if not isinstance(items, list):
            raise ImportRefusedError(DAMAGED)
        if len(items) > most:
            words = name.replace("_", " ")
            raise ImportRefusedError(
                f"The file has {len(items):,} {words}. An account online can have "
                f"{most:,}."
            )
        return items

    def _each(self, items: list[Any], read: Callable[[Any], T | None]) -> list[T]:
        found = []
        for item in items:
            if len(self._problems) >= MOST_PROBLEMS:
                break
            value = read(item)
            if value is not None:
                found.append(value)
        return found

    def _expense(self, item: Any) -> Expense | None:
        fields = _fields(item, _EXPENSE)
        try:
            number = parse_expense_id(_text(fields["id"]))
            if not 1 <= number <= MAX_NUMBER:
                raise ImportRefusedError(DAMAGED)
            name = format_expense_id(number)
            day, amount = parse_date(_text(fields["date"])), _amount(fields["amount"])
        except ValidationError:
            raise ImportRefusedError(DAMAGED) from None
        category = self._words(fields["category"], name, "category", MAX_CATEGORY)
        words = self._words(fields["description"], name, "description", MAX_DESCRIPTION)
        if category is None or words is None:
            return None
        return Expense(name, day, amount, category, words)

    def _budget_change(self, item: Any) -> BudgetChange | None:
        fields = _fields(item, _BUDGET)
        try:
            month = Month.parse(_text(fields["from"]))
            amount = None if fields["amount"] is None else _amount(fields["amount"])
        except ValidationError:
            raise ImportRefusedError(DAMAGED) from None
        if fields["category"] is None:
            return BudgetChange(None, month, amount)
        category = self._words(
            fields["category"], f"Budget from {month}", "category", MAX_CATEGORY
        )
        return None if category is None else BudgetChange(category, month, amount)

    def _custom_category(self, item: Any) -> str | None:
        return self._words(item, "Your categories", "name", MAX_CATEGORY)

    def _words(self, value: Any, place: str, what: str, most: int) -> str | None:
        """Return a text without NUL characters, or note what is wrong with it."""
        text = _text(value)
        self._hidden += text.count("\0")
        text = text.replace("\0", "").strip()
        if not text:
            self._problems.append(f"{place}: the {what} is empty.")
            return None
        if len(text) > most:
            self._problems.append(
                f"{place}: the {what} has {len(text):,} characters. "
                f"At most {most} are possible online."
            )
            return None
        return text

    def _currency_symbol(self) -> str:
        settings = self._document["settings"]
        # The time zone stays the one of this account.
        if not isinstance(settings, dict) or settings.keys() - {"time_zone"} != {
            CURRENCY_SYMBOL
        }:
            raise ImportRefusedError(DAMAGED)
        try:
            return parse_currency_symbol(_text(settings[CURRENCY_SYMBOL]))
        except ValidationError:
            raise ImportRefusedError(DAMAGED) from None

    @staticmethod
    def _check_repeats(
        expenses: Sequence[Expense], budgets: Sequence[BudgetChange]
    ) -> None:
        numbers = {expense.id for expense in expenses}
        months = {budget_key(change) for change in budgets}
        if len(numbers) != len(expenses) or len(months) != len(budgets):
            raise ImportRefusedError(DAMAGED)

    def _check_summary(self, everything: Everything, names: int) -> None:
        """Compare with what the file says about itself, so a cut one is noticed."""
        summary = _fields(self._document["summary"], _SUMMARY)
        found = {
            "expenses": len(everything.expenses),
            "total": str(everything.total),
            "budget_changes": len(everything.budget_changes),
            "custom_categories": names,
        }
        if summary != found:
            raise ImportRefusedError(DAMAGED)


def budget_key(change: BudgetChange) -> tuple[str | None, Month]:
    """Return what there can be only one of."""
    name = None if change.category is None else change.category.casefold()
    return name, change.effective_from


def _combine(names: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Keep the first spelling of each category, and return the others too."""
    kept: dict[str, str] = {}
    combined = []
    for name in names:
        if name.casefold() in kept:
            combined.append(name)
        else:
            kept[name.casefold()] = name
    return tuple(kept.values()), tuple(combined)


def _fields(item: Any, names: set[str]) -> Mapping[str, Any]:
    if not isinstance(item, dict) or item.keys() != names:
        raise ImportRefusedError(DAMAGED)
    return item


def _text(value: Any) -> str:
    """Return a text that can be stored: JSON can hold halves of characters."""
    if not isinstance(value, str):
        raise ImportRefusedError(DAMAGED)
    try:
        value.encode()
    except UnicodeEncodeError:
        raise ImportRefusedError(DAMAGED) from None
    return value


def _amount(value: Any) -> Decimal:
    """Return an amount that is written exactly as PennyTrack writes it."""
    if not _AMOUNT.fullmatch(_text(value)):
        raise ImportRefusedError(DAMAGED)
    return parse_amount(value)
