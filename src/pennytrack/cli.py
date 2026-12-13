"""Command-line interface for PennyTrack.

This module only talks to the user. Validation rules live in validation.py and
use cases in services.py, so nothing here reads or writes files directly.
"""

import argparse
import datetime
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypeVar

from pennytrack import __version__
from pennytrack.models import Expense
from pennytrack.services import ExpenseNotFoundError, ExpenseService
from pennytrack.storage import JsonExpenseRepository, StorageError
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_text,
)

T = TypeVar("T")

MENU = """
Menu
  1. Add expense
  2. View all expenses
  3. View expense by ID
  4. Quit (or q)"""

_HEADERS = ("ID", "Date", "Amount", "Category", "Description")
_AMOUNT_COLUMN = 2


def format_expenses(expenses: Sequence[Expense]) -> str:
    """Return expenses as an aligned text table: header, rule, one row each."""
    rows = [
        (e.id, e.date.isoformat(), str(e.amount), e.category, e.description)
        for e in expenses
    ]
    widths = [
        max([len(header), *(len(row[i]) for row in rows)])
        for i, header in enumerate(_HEADERS)
    ]

    def line(cells: Sequence[str]) -> str:
        padded = [
            cell.rjust(width) if index == _AMOUNT_COLUMN else cell.ljust(width)
            for index, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        return "  ".join(padded).rstrip()

    rule = "  ".join("-" * width for width in widths)
    return "\n".join([line(_HEADERS), rule, *(line(row) for row in rows)])


def format_expense_detail(expense: Expense) -> str:
    """Return one expense as labelled lines."""
    return "\n".join(
        [
            f"ID:          {expense.id}",
            f"Date:        {expense.date.isoformat()}",
            f"Amount:      {expense.amount}",
            f"Category:    {expense.category}",
            f"Description: {expense.description}",
        ]
    )


class Cli:
    """An interactive menu that drives an ExpenseService.

    Input, output and "today" are passed in so tests can script a whole
    session without a keyboard, a terminal or the real clock.
    """

    def __init__(
        self,
        service: ExpenseService,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        today: Callable[[], datetime.date] = datetime.date.today,
    ) -> None:
        self._service = service
        self._input = input_fn
        self._output = output_fn
        self._today = today
        self._actions: dict[str, Callable[[], None]] = {
            "1": self._add,
            "2": self._view_all,
            "3": self._view_one,
        }

    def run(self) -> None:
        """Show the menu until the user quits or input ends."""
        self._output("PennyTrack - personal expense tracker")
        try:
            while True:
                self._output(MENU)
                choice = self._input("Choose an option: ").strip().lower()
                if choice in {"4", "q"}:
                    break
                action = self._actions.get(choice)
                if action is None:
                    self._output("Unknown option. Enter a number from 1 to 4.")
                    continue
                try:
                    action()
                except (ValidationError, ExpenseNotFoundError, StorageError) as exc:
                    self._output(f"Error: {exc}")
        except (EOFError, KeyboardInterrupt):
            self._output("")
        self._output("Goodbye.")

    def _ask(self, prompt: str, parse: Callable[[str], T]) -> T:
        """Prompt until parse() accepts the answer."""
        while True:
            raw = self._input(prompt)
            try:
                return parse(raw)
            except ValidationError as exc:
                self._output(f"Invalid input: {exc}")

    def _parse_date_or_today(self, raw: str) -> datetime.date:
        if not raw.strip():
            return self._today()
        return parse_date(raw)

    def _choose_category(self, categories: list[str]) -> str:
        self._output("Categories:")
        for number, name in enumerate(categories, start=1):
            self._output(f"  {number}. {name}")

        def parse(raw: str) -> str:
            text = raw.strip()
            # isascii() matters: str.isdigit() is also True for characters
            # such as superscript 2, which int() cannot convert.
            if text.isascii() and text.isdigit():
                number = int(text)
                if 1 <= number <= len(categories):
                    return categories[number - 1]
                raise ValidationError(
                    f"Choose a number from 1 to {len(categories)}, "
                    "or type a new category name."
                )
            name = require_text(raw, "Category")
            for existing in categories:
                if existing.casefold() == name.casefold():
                    return existing
            return name

        return self._ask("Category (number or new name): ", parse)

    def _add(self) -> None:
        # Load categories first: if storage is unreadable we fail before the
        # user has typed anything.
        categories = self._service.list_categories()
        self._output("Add a new expense")
        expense_date = self._ask(
            "Date (YYYY-MM-DD, Enter for today): ", self._parse_date_or_today
        )
        amount = self._ask("Amount: ", parse_amount)
        category = self._choose_category(categories)
        description = self._ask(
            "Description: ", lambda raw: require_text(raw, "Description")
        )
        expense = self._service.add_expense(expense_date, amount, category, description)
        self._output(f"Added {expense.id}.")

    def _view_all(self) -> None:
        expenses = self._service.list_expenses()
        if not expenses:
            self._output("No expenses recorded yet.")
            return
        self._output(format_expenses(expenses))
        count = len(expenses)
        self._output(f"{count} expense{'s' if count != 1 else ''}.")

    def _view_one(self) -> None:
        expense_id = self._input("Expense ID: ").strip().upper()
        self._output(format_expense_detail(self._service.get_expense(expense_id)))


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="pennytrack",
        description="A local-first personal expense tracker.",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="JSON data file to use (default: ~/.pennytrack/expenses.json)",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run PennyTrack and return a process exit code."""
    args = build_parser().parse_args(argv)
    repository = JsonExpenseRepository(args.data_file)
    service = ExpenseService(repository)
    try:
        service.list_expenses()
    except StorageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Data file: {repository.path}")
    Cli(service).run()
    return 0
