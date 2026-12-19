"""Command-line interface for PennyTrack.

This module only talks to the user. Validation rules live in validation.py,
use cases in services.py, calculations in reporting.py and file output in
export.py, so nothing here reads or writes files directly.
"""

import argparse
import datetime
import shlex
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import TypeVar

from pennytrack import __version__
from pennytrack.category_service import CategoryService
from pennytrack.csv_import import (
    CsvImportError,
    format_plan,
    plan_import,
    read_import_file,
)
from pennytrack.export import (
    DEFAULT_EXPORT_NAME,
    ExportError,
    ExportFileExistsError,
    export_expenses,
    resolve_export_path,
)
from pennytrack.import_service import run_import
from pennytrack.json_migration import format_report, migrate_json_to_sqlite
from pennytrack.lock import (
    HOLDER_IMPORT_CSV,
    HOLDER_MENU,
    HOLDER_MIGRATE_JSON,
    HOLDER_SERVE,
    DatabaseLock,
    LockError,
    acquire_lock,
)
from pennytrack.models import Expense
from pennytrack.reporting import (
    GroupTotal,
    Summary,
    summarise,
    totals_by_category,
    totals_by_month,
)
from pennytrack.repository import ExpenseNotFoundError
from pennytrack.services import SORT_FIELDS, ExpenseService
from pennytrack.sqlite_repository import SqliteExpenseRepository, default_database_path
from pennytrack.storage import StorageError, default_data_path
from pennytrack.validation import (
    ValidationError,
    parse_amount,
    parse_date,
    require_plain_text,
    require_text,
)

T = TypeVar("T")

MENU = """
Menu
  1. Add expense
  2. View all expenses
  3. View expense by ID
  4. Search, filter and sort
  5. Edit expense
  6. Delete expense
  7. Reports
  8. Export to CSV
  9. Quit (or q)"""

_HEADERS = ("ID", "Date", "Amount", "Category", "Description")
_AMOUNT_COLUMN = 2
_ORDERS = ("asc", "desc")
_YES = {"y", "yes"}
_HANDLED_ERRORS = (
    ValidationError,
    ExpenseNotFoundError,
    StorageError,
    ExportError,
)
# The web app's port. 5000 and 7000 are avoided because macOS uses them for
# AirPlay Receiver, and ports below 1024 are reserved for the system (ADR 0019).
DEFAULT_PORT = 8765
_PORTS = range(1024, 65536)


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


def format_summary(summary: Summary) -> str:
    """Return the headline report figures as labelled lines.

    Only call this for a non-empty summary: the average, smallest and largest
    amounts are None when there are no expenses.
    """
    return "\n".join(
        [
            f"Expenses: {summary.count}",
            f"Total:    {summary.total}",
            f"Average:  {summary.average}",
            f"Smallest: {summary.minimum}",
            f"Largest:  {summary.maximum}",
        ]
    )


def format_group_totals(heading: str, groups: Sequence[GroupTotal]) -> str:
    """Return group totals as a table with the given first-column heading."""
    headers = (heading, "Count", "Total")
    rows = [(group.label, str(group.count), str(group.total)) for group in groups]
    widths = [
        max([len(header), *(len(row[i]) for row in rows)])
        for i, header in enumerate(headers)
    ]

    def line(cells: Sequence[str]) -> str:
        padded = [
            cell.ljust(width) if index == 0 else cell.rjust(width)
            for index, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        return "  ".join(padded).rstrip()

    rule = "  ".join("-" * width for width in widths)
    return "\n".join([line(headers), rule, *(line(row) for row in rows)])


def _optional(parse: Callable[[str], T]) -> Callable[[str], T | None]:
    """Wrap a parser so a blank answer means "skip" (None)."""

    def parse_or_skip(raw: str) -> T | None:
        if not raw.strip():
            return None
        return parse(raw)

    return parse_or_skip


def _parse_choice(raw: str, options: Sequence[str], default: str) -> str:
    text = raw.strip().casefold()
    if not text:
        return default
    if text in options:
        return text
    raise ValidationError(f"Choose one of: {', '.join(options)}.")


def _parse_export_path(raw: str) -> Path:
    """A blank answer means the default export file name."""
    return resolve_export_path(raw if raw.strip() else DEFAULT_EXPORT_NAME)


def _category_parser(categories: list[str]) -> Callable[[str], str]:
    """Return a parser for a category given as a menu number or a name."""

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
        name = require_plain_text(raw, "Category")
        for existing in categories:
            if existing.casefold() == name.casefold():
                return existing
        return name

    return parse


class Cli:
    """An interactive menu that drives an ExpenseService.

    Input, output and "today" are passed in so tests can script a whole
    session without a keyboard, a terminal or the real clock. ``categories``
    lists the categories to offer. It defaults to the expense service's list
    (defaults and categories in use); the real menu passes the category
    service's list, which also has the custom categories (FR-13).
    """

    def __init__(
        self,
        service: ExpenseService,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        today: Callable[[], datetime.date] = datetime.date.today,
        categories: Callable[[], list[str]] | None = None,
    ) -> None:
        self._service = service
        self._categories = service.list_categories if categories is None else categories
        self._input = input_fn
        self._output = output_fn
        self._today = today
        self._actions: dict[str, Callable[[], None]] = {
            "1": self._add,
            "2": self._view_all,
            "3": self._view_one,
            "4": self._find,
            "5": self._edit,
            "6": self._delete,
            "7": self._report,
            "8": self._export,
        }

    def run(self) -> None:
        """Show the menu until the user quits or input ends."""
        self._output("PennyTrack - personal expense tracker")
        try:
            while True:
                self._output(MENU)
                choice = self._input("Choose an option: ").strip().lower()
                if choice in {"9", "q"}:
                    break
                action = self._actions.get(choice)
                if action is None:
                    self._output("Unknown option. Enter a number from 1 to 9.")
                    continue
                try:
                    action()
                except _HANDLED_ERRORS as exc:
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

    def _ask_date_range(
        self,
    ) -> tuple[datetime.date | None, datetime.date | None]:
        """Ask for an optional From and To date; To cannot be before From."""
        start = self._ask("From date (YYYY-MM-DD): ", _optional(parse_date))

        def parse_end(raw: str) -> datetime.date:
            end_date = parse_date(raw)
            if start is not None and end_date < start:
                raise ValidationError("The 'To' date cannot be before 'From'.")
            return end_date

        end = self._ask("To date (YYYY-MM-DD): ", _optional(parse_end))
        return start, end

    def _show_categories(self, categories: list[str]) -> None:
        self._output("Categories:")
        for number, name in enumerate(categories, start=1):
            self._output(f"  {number}. {name}")

    def _choose_category(self, categories: list[str]) -> str:
        self._show_categories(categories)
        return self._ask(
            "Category (number or new name): ", _category_parser(categories)
        )

    def _ask_expense_id(self) -> str:
        return self._input("Expense ID: ").strip().upper()

    def _add(self) -> None:
        # Load categories first: if storage is unreadable we fail before the
        # user has typed anything.
        categories = self._categories()
        self._output("Add a new expense")
        expense_date = self._ask(
            "Date (YYYY-MM-DD, Enter for today): ", self._parse_date_or_today
        )
        amount = self._ask("Amount: ", parse_amount)
        category = self._choose_category(categories)
        description = self._ask(
            "Description: ", lambda raw: require_plain_text(raw, "Description")
        )
        expense = self._service.add_expense(expense_date, amount, category, description)
        self._output(f"Added {expense.id}.")

    def _show_expenses(self, expenses: list[Expense], noun: str) -> None:
        count = len(expenses)
        self._output(format_expenses(expenses))
        self._output(f"{count} {noun}{'s' if count != 1 else ''}.")

    def _view_all(self) -> None:
        expenses = self._service.list_expenses()
        if not expenses:
            self._output("No expenses recorded yet.")
            return
        self._show_expenses(expenses, "expense")

    def _view_one(self) -> None:
        expense = self._service.get_expense(self._ask_expense_id())
        self._output(format_expense_detail(expense))

    def _find(self) -> None:
        self._output("Search, filter and sort (press Enter to skip a question)")
        text = self._ask(
            "Search text (ID, description or category): ",
            _optional(lambda raw: require_text(raw, "Search text")),
        )
        start, end = self._ask_date_range()
        category = self._ask(
            "Category: ", _optional(lambda raw: require_text(raw, "Category"))
        )
        min_amount = self._ask("Minimum amount: ", _optional(parse_amount))

        def parse_max(raw: str) -> Decimal:
            maximum = parse_amount(raw)
            if min_amount is not None and maximum < min_amount:
                raise ValidationError("The maximum cannot be below the minimum.")
            return maximum

        max_amount = self._ask("Maximum amount: ", _optional(parse_max))
        sort_by = self._ask(
            f"Sort by ({' or '.join(SORT_FIELDS)}, Enter for date): ",
            lambda raw: _parse_choice(raw, SORT_FIELDS, "date"),
        )
        order = self._ask(
            f"Order ({' or '.join(_ORDERS)}, Enter for asc): ",
            lambda raw: _parse_choice(raw, _ORDERS, "asc"),
        )

        results = self._service.find_expenses(
            text=text,
            start=start,
            end=end,
            category=category,
            min_amount=min_amount,
            max_amount=max_amount,
            sort_by=sort_by,
            descending=order == "desc",
        )
        if not results:
            self._output("No matching expenses.")
            return
        self._show_expenses(results, "matching expense")

    def _edit(self) -> None:
        current = self._service.get_expense(self._ask_expense_id())
        self._output(format_expense_detail(current))
        self._output("Press Enter to keep a value.")
        new_date = self._ask(
            f"Date [{current.date.isoformat()}]: ", _optional(parse_date)
        )
        new_amount = self._ask(f"Amount [{current.amount}]: ", _optional(parse_amount))
        categories = self._categories()
        self._show_categories(categories)
        new_category = self._ask(
            f"Category [{current.category}] (number or new name): ",
            _optional(_category_parser(categories)),
        )
        new_description = self._ask(
            "Description: ",
            _optional(lambda raw: require_plain_text(raw, "Description")),
        )
        if (new_date, new_amount, new_category, new_description) == (
            None,
            None,
            None,
            None,
        ):
            self._output("No changes made.")
            return
        updated = self._service.update_expense(
            current.id,
            expense_date=new_date,
            amount=new_amount,
            category=new_category,
            description=new_description,
        )
        self._output(f"Updated {updated.id}.")

    def _delete(self) -> None:
        expense = self._service.get_expense(self._ask_expense_id())
        self._output(format_expense_detail(expense))
        answer = self._input("Delete this expense? Type 'yes' to confirm: ")
        if answer.strip().casefold() not in _YES:
            self._output("Cancelled. Nothing was deleted.")
            return
        self._service.delete_expense(expense.id)
        self._output(f"Deleted {expense.id}.")

    def _report(self) -> None:
        self._output("Report (press Enter to skip a question)")
        start, end = self._ask_date_range()
        expenses = self._service.find_expenses(start=start, end=end)
        summary = summarise(expenses)
        if summary.count == 0:
            self._output("No expenses to report.")
            return
        self._output(format_summary(summary))
        self._output("")
        self._output("By category")
        self._output(format_group_totals("Category", totals_by_category(expenses)))
        self._output("")
        self._output("By month")
        self._output(format_group_totals("Month", totals_by_month(expenses)))

    def _export(self) -> None:
        self._output("Export to CSV (press Enter to skip a question)")
        start, end = self._ask_date_range()
        expenses = self._service.find_expenses(start=start, end=end)
        if not expenses:
            self._output("No expenses to export.")
            return
        path = self._ask(f"File name [{DEFAULT_EXPORT_NAME}]: ", _parse_export_path)
        try:
            count = export_expenses(path, expenses)
        except ExportFileExistsError:
            answer = self._input(f"{path} already exists. Type 'yes' to overwrite: ")
            if answer.strip().casefold() not in _YES:
                self._output("Cancelled. Nothing was exported.")
                return
            count = export_expenses(path, expenses, overwrite=True)
        noun = "expense" if count == 1 else "expenses"
        self._output(f"Exported {count} {noun} to {path.resolve()}.")


def parse_port(text: str) -> int:
    """Read the port for ``serve``. argparse shows the message on failure."""
    if text.isascii() and text.isdigit() and int(text) in _PORTS:
        return int(text)
    lowest, highest = _PORTS.start, _PORTS.stop - 1
    raise argparse.ArgumentTypeError(
        f"must be a whole number from {lowest} to {highest}, not '{text}'"
    )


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
        help="SQLite database file to use (default: ~/.pennytrack/pennytrack.db)",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    migrate = commands.add_parser(
        "migrate-json",
        help="copy your 1.0 JSON data into a new SQLite database",
        description=(
            "Copy 1.0 JSON data into a SQLite database. The JSON file is "
            "never changed. The database must be new or empty."
        ),
    )
    migrate.add_argument(
        "--json-file",
        type=Path,
        default=None,
        help="1.0 JSON data file (default: ~/.pennytrack/expenses.json)",
    )
    migrate.add_argument(
        "--db-file",
        type=Path,
        default=None,
        help="SQLite database to create (default: ~/.pennytrack/pennytrack.db)",
    )
    import_csv = commands.add_parser(
        "import-csv",
        help="preview or import expenses from a CSV file",
        description=(
            "Check a CSV file and show what would be imported. Nothing is "
            "saved unless you add --apply. If any row is invalid, nothing is "
            "imported."
        ),
    )
    import_csv.add_argument(
        "csv_file", type=Path, metavar="FILE", help="CSV file to import"
    )
    import_csv.add_argument(
        "--db-file",
        type=Path,
        default=None,
        help="SQLite database to import into (default: ~/.pennytrack/pennytrack.db)",
    )
    import_csv.add_argument(
        "--apply",
        action="store_true",
        help="save the import (without this, only a preview is shown)",
    )
    import_csv.add_argument(
        "--include-duplicates",
        action="store_true",
        help="import duplicate rows too (by default they are skipped)",
    )
    serve = commands.add_parser(
        "serve",
        help="start the web app on this computer",
        description=(
            "Start PennyTrack's web app. It listens on 127.0.0.1 only, so only "
            "this computer can reach it, and it has no login. Press Ctrl+C to "
            "stop it."
        ),
    )
    serve.add_argument(
        "--db-file",
        type=Path,
        default=None,
        help="SQLite database to use (default: ~/.pennytrack/pennytrack.db)",
    )
    serve.add_argument(
        "--port",
        type=parse_port,
        default=DEFAULT_PORT,
        help=f"port to listen on, from 1024 to 65535 (default: {DEFAULT_PORT})",
    )
    return parser


def make_output_safe() -> None:
    """Make printing never fail on text the terminal cannot show.

    A console or redirected stream with a limited encoding (such as cp1252)
    raises UnicodeEncodeError for characters outside it. Replacing those with
    "?" keeps the app running. Stored data is never affected.
    """
    for stream in (sys.stdout, sys.stderr):
        # Some streams (or None, when there is no console) cannot be
        # reconfigured; those are left alone.
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def run_migration(json_file: Path | None, db_file: Path | None) -> int:
    """Run the one-time 1.0 JSON to SQLite migration and print its report."""
    json_path = default_data_path() if json_file is None else json_file
    db_path = default_database_path() if db_file is None else db_file
    problem = database_file_problem(db_path)
    if problem is not None:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    lock = take_lock(db_path, HOLDER_MIGRATE_JSON)
    if lock is None:
        return 1
    with lock:
        try:
            report = migrate_json_to_sqlite(json_path, db_path)
        except StorageError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    print(format_report(report))
    return 0


def take_lock(db_path: Path, holder: str) -> DatabaseLock | None:
    """Take the database's lock for a command, or print why not and return None.

    The app, the menu, serve, migrate-json and import-csv --apply share one
    lock, so only one of them changes a database at a time (ADR 0026).
    """
    try:
        return acquire_lock(db_path, holder)
    except LockError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return None


def run_import_csv(
    csv_file: Path,
    db_file: Path | None,
    *,
    apply: bool,
    include_duplicates: bool,
) -> int:
    """Preview a CSV import, and save it only when apply is True.

    A preview only reads, so only --apply takes the database's lock.
    """
    problem = database_problem(db_file)
    if problem is not None:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    db_path = default_database_path() if db_file is None else db_file
    if not apply:
        return import_csv(csv_file, db_path, apply=False, include_duplicates=False)
    lock = take_lock(db_path, HOLDER_IMPORT_CSV)
    if lock is None:
        return 1
    with lock:
        return import_csv(
            csv_file, db_path, apply=True, include_duplicates=include_duplicates
        )


def import_csv(
    csv_file: Path, db_path: Path, *, apply: bool, include_duplicates: bool
) -> int:
    """Preview or apply a CSV import on ``db_path`` and print the result."""
    try:
        text = read_import_file(csv_file)
        repository = SqliteExpenseRepository(db_path)
        # A preview must not create files, and listing a missing database would.
        existing = repository.list_all() if db_path.exists() else []
        plan = plan_import(text, existing)
        print(f"{'Importing' if apply else 'Previewing'} {csv_file}")
        print(format_plan(plan, include_duplicates=include_duplicates))
        if plan.errors:
            return 1
        if not apply:
            print("\nThis was a preview. Nothing was saved. Add --apply to import.")
            return 0
        result = run_import(
            repository, db_path, plan, include_duplicates=include_duplicates
        )
    except (CsvImportError, StorageError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not result.imported:
        print("\nNothing to import.")
        return 0
    if result.backup is None:
        print("\nNo backup was needed: the database did not exist yet.")
    else:
        print(f"\nBackup of your database before the import: {result.backup.path}")
        for removed in result.backup.removed:
            print(f"Removed an old import backup: {removed}")
    imported = result.imported
    if len(imported) == 1:
        print(f"Imported 1 expense ({imported[0].id}).")
    else:
        print(
            f"Imported {len(imported)} expenses "
            f"({imported[0].id} to {imported[-1].id})."
        )
    return 0


_SQLITE_HEADER = b"SQLite format 3\x00"


def database_problem(data_file: Path | None) -> str | None:
    """Say why the menu, serve or import-csv cannot use the database, or None.

    With no file named, 1.0 data that has not been migrated yet stops the
    command, so a new, empty database never hides it. Then the database file
    itself is checked, as in database_file_problem().
    """
    if data_file is None:
        db_path = default_database_path()
        json_path = default_data_path()
        if not db_path.exists() and json_path.exists():
            return (
                f"Found 1.0 data in {json_path} but no database at {db_path}. "
                "Run 'pennytrack migrate-json' to copy your data into the new "
                "database. Your JSON file is not changed."
            )
    else:
        db_path = data_file
    return database_file_problem(db_path)


def database_file_problem(db_path: Path) -> str | None:
    """Say why ``db_path`` cannot be used as a database, or None when it can.

    This only looks. It never creates, changes or opens a file as a database.
    A missing database is fine: it is created on first use (ADR 0012).
    """
    if db_path.is_dir():
        return f"{db_path} is a folder, not a database file."
    try:
        with db_path.open("rb") as handle:
            header = handle.read(len(_SQLITE_HEADER))
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"{db_path} cannot be read: {exc.strerror or exc}"
    if header and not header == _SQLITE_HEADER:
        return (
            f"{db_path} is not a SQLite database. If it is a 1.0 JSON data "
            "file, copy it into a database with: pennytrack migrate-json "
            f"--json-file {shlex.quote(str(db_path))}"
        )
    return None


def run_menu(data_file: Path | None) -> int:
    """Open the interactive menu on the SQLite database."""
    problem = database_problem(data_file)
    if problem is not None:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    db_path = default_database_path() if data_file is None else data_file
    lock = take_lock(db_path, HOLDER_MENU)
    if lock is None:
        return 1
    with lock:
        return open_menu(db_path)


def open_menu(db_path: Path) -> int:
    """Check the database at ``db_path`` and run the menu on it."""
    # The first open may create the database. After that, a database that
    # disappears is reported, never replaced by an empty one (ADR 0023).
    repository = SqliteExpenseRepository(db_path, create=False)
    service = ExpenseService(repository)
    try:
        SqliteExpenseRepository(db_path).check()
        service.list_expenses()
    except StorageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Database: {repository.path}")
    # The same list as the web app, so custom categories appear in both.
    categories = CategoryService(repository, repository)
    Cli(service, categories=categories.list_categories).run()
    return 0


def run_serve(db_file: Path | None, port: int) -> int:
    """Run the web app on 127.0.0.1 until Ctrl+C (ADR 0019).

    The database gets the same checks as in the menu and is opened once before
    the server starts, so a problem is reported here and not in the browser.
    After that the web app never creates it again (ADR 0023). The database's
    lock is held until the server stops (ADR 0026).
    """
    problem = database_problem(db_file)
    if problem is not None:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    db_path = (default_database_path() if db_file is None else db_file).absolute()
    lock = take_lock(db_path, HOLDER_SERVE)
    if lock is None:
        return 1
    with lock:
        return serve(db_path, port)


def serve(db_path: Path, port: int) -> int:
    """Check the database at ``db_path``, then run the web app on ``port``."""
    # Imported here so that the menu and the other commands start without
    # loading Flask and Waitress.
    from pennytrack.web import create_app
    from pennytrack.web.security import session_cookie_name
    from pennytrack.web.server import HOST, LocalServer, PortInUseError

    try:
        startup = SqliteExpenseRepository(db_path)
        startup.check()
        startup.list_all()
    except StorageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    settings = {
        # Browsers share cookies between ports, so each port gets its own
        # cookie and two PennyTracks never reject each other's forms (ADR 0021).
        "SESSION_COOKIE_NAME": session_cookie_name(port),
        "CREATE_MISSING_DATABASE": False,
    }
    app = create_app(db_path, settings)
    try:
        server = LocalServer.open(app, port)
    except PortInUseError:
        other = port - 1 if port == _PORTS.stop - 1 else port + 1
        print(
            f"Error: port {port} is already in use, perhaps by a PennyTrack that "
            "is still running. Stop it, or choose another port, for example: "
            f"pennytrack serve --port {other}",
            file=sys.stderr,
        )
        return 1
    except OSError as exc:
        reason = exc.strerror or exc
        print(f"Error: cannot listen on {HOST}:{port}: {reason}", file=sys.stderr)
        return 1
    print(f"PennyTrack {__version__} web app")
    print(f"Database: {db_path}")
    print(f"Open {server.address} in your browser.")
    print("Only this computer can reach it, and there is no login.")
    # flush, so the address shows at once even when the output goes to a pipe.
    print("Press Ctrl+C to stop.", flush=True)
    server.serve_until_stopped()
    print("PennyTrack stopped.")
    return 0


def data_file_refused(command: str, purpose: str, data_file: Path) -> str:
    """Explain that --data-file is for the menu, and show the command to use.

    --data-file goes before a command, so without this check it would be
    ignored and the command would use the default database instead.
    ``command`` is the start of the command to suggest, such as "serve".
    """
    target = shlex.quote(str(data_file))
    return (
        f"Error: --data-file only applies to the menu. To {purpose} that "
        f"database, run: pennytrack {command} --db-file {target}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run PennyTrack and return a process exit code."""
    make_output_safe()
    args = build_parser().parse_args(argv)
    if args.command is not None and args.data_file is not None:
        suggestions = {
            "serve": ("serve", "serve"),
            "import-csv": (
                f"import-csv {shlex.quote(str(getattr(args, 'csv_file', '')))}",
                "import into",
            ),
            "migrate-json": ("migrate-json", "migrate into"),
        }
        command, purpose = suggestions[args.command]
        print(data_file_refused(command, purpose, args.data_file), file=sys.stderr)
        return 1
    if args.command == "migrate-json":
        return run_migration(args.json_file, args.db_file)
    if args.command == "import-csv":
        return run_import_csv(
            args.csv_file,
            args.db_file,
            apply=args.apply,
            include_duplicates=args.include_duplicates,
        )
    if args.command == "serve":
        return run_serve(args.db_file, args.port)
    return run_menu(args.data_file)
