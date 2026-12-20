"""Importing 1.0 data from inside the Mac app (FR-32, Step 16).

Where this fits: the pages that choose, preview and import a 1.0
``expenses.json``. The work is done by the same migration service as
``pennytrack migrate-json`` (json_migration.py), so the rules are the same: a
database with no expenses only, the JSON file never changed and a copy of it
kept beside it, every expense written in one go and read back before it is
kept. Before that, the database gets the same backup as a CSV import.

The file is picked with the Mac's open dialog (web/desktop.py), so the app
knows where it really is. The page never sends a path: the chosen file is
kept by the app, and the import sends only the SHA-256 of what the preview
showed, so a file that changed in between is previewed again instead of
imported. Only in the app; browser mode keeps ``pennytrack migrate-json``.
"""

import threading
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from pennytrack.import_backup import (
    backup_before_import,
    discard_import_backup,
    prune_import_backups,
)
from pennytrack.json_migration import (
    MigrationReport,
    file_sha256,
    migrate_json_to_sqlite,
    preview_json,
)
from pennytrack.models import Expense
from pennytrack.repository import StorageError
from pennytrack.web.context import currency_symbol, database_path, expense_service
from pennytrack.web.desktop import desktop_actions, found_json_data
from pennytrack.web.formatting import format_amount

import_1_0 = Blueprint("import_1_0", __name__)

# pywebview allows only letters, digits and spaces in the description.
JSON_FILE_TYPES = ("JSON files (*.json)",)
CHOSEN_KEY = "pennytrack_1_0_choice"
CHANGED_SINCE_PREVIEW = (
    "The file changed after the preview, so nothing was imported. Check this "
    "new preview, then import again."
)
NOT_EMPTY = (
    "A 1.0 import only goes into a database with no expenses, so nothing was imported."
)


class ChosenFile:
    """The 1.0 file chosen in the app's window, kept by the app, not the page."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Path | None = None

    def get(self) -> Path | None:
        with self._lock:
            return self._path

    def set(self, path: Path) -> None:
        with self._lock:
            self._path = path

    def clear(self) -> None:
        with self._lock:
            self._path = None


@dataclass(frozen=True)
class CheckRow:
    """One line of the verification report: the file against the database."""

    label: str
    in_file: str
    in_database: str

    @property
    def matches(self) -> bool:
        return self.in_file == self.in_database


def chosen_file() -> ChosenFile:
    """Return the app's chosen 1.0 file (one per app)."""
    return current_app.extensions.setdefault(CHOSEN_KEY, ChosenFile())


def require_app() -> None:
    """Refuse these pages in browser mode, which has no open dialog."""
    if desktop_actions() is None:
        abort(404)


def back_to_import_export() -> ResponseReturnValue:
    return redirect(url_for("pages.import_export") + "#import-1-0", code=303)


@import_1_0.post("/import-1.0/choose")
def choose_file() -> ResponseReturnValue:
    """Ask for an expenses.json with the Mac's open dialog, then preview it."""
    actions = desktop_actions()
    if actions is None:
        abort(404)
    path = actions.choose_open_path(JSON_FILE_TYPES)
    if path is None:
        return back_to_import_export()
    chosen_file().set(path)
    return redirect(url_for("import_1_0.preview"), code=303)


@import_1_0.post("/import-1.0/found")
def choose_found_file() -> ResponseReturnValue:
    """Preview the 1.0 data found in the data folder ("Import it now")."""
    require_app()
    found = found_json_data()
    if found is None:
        flash("There is no PennyTrack 1.0 data in the data folder any more.", "error")
        return back_to_import_export()
    chosen_file().set(found)
    return redirect(url_for("import_1_0.preview"), code=303)


@import_1_0.get("/import-1.0")
def preview() -> ResponseReturnValue:
    """Show what the chosen file holds. Nothing is imported yet."""
    require_app()
    path = chosen_file().get()
    if path is None:
        return back_to_import_export()
    return render_preview(path)


@import_1_0.post("/import-1.0/import")
def import_file() -> ResponseReturnValue:
    """Back up the database, then import the previewed file (FR-32)."""
    require_app()
    path = chosen_file().get()
    if path is None:
        return back_to_import_export()
    try:
        current = file_sha256(path)
    except StorageError as error:
        return render_preview(path, notice=str(error), status=400)
    if not request.form.get("sha256", "") == current:
        return render_preview(path, notice=CHANGED_SINCE_PREVIEW, status=409)
    if expense_service().list_expenses():
        return render_preview(path, notice=NOT_EMPTY, status=409)
    database = database_path()
    try:
        backup = backup_before_import(database)
    except StorageError as error:
        message = f"{error} Nothing was imported."
        return render_preview(path, notice=message, status=503)
    try:
        report = migrate_json_to_sqlite(path, database)
    except StorageError as error:
        if backup is not None:
            discard_import_backup(backup)
        return render_preview(path, notice=str(error), status=500)
    prune_import_backups(database)
    chosen_file().clear()
    stored = expense_service().list_expenses()
    return render_template(
        "import_1_0_done.html",
        report=report,
        backup=backup,
        rows=check_rows(report, stored),
    )


def render_preview(
    path: Path, *, notice: str | None = None, status: int = 200
) -> ResponseReturnValue:
    """Render the preview of ``path``, or why it cannot be imported."""
    has_expenses = bool(expense_service().list_expenses())
    try:
        found = preview_json(path)
    except StorageError as error:
        page = render_template(
            "import_1_0.html", path=path, preview=None, error=str(error), notice=None
        )
        return page, 400
    page = render_template(
        "import_1_0.html",
        path=path,
        preview=found,
        error=None,
        notice=notice,
        has_expenses=has_expenses,
        total=format_amount(found.total, currency_symbol()),
    )
    return page, status


def check_rows(report: MigrationReport, stored: list[Expense]) -> list[CheckRow]:
    """Compare what the file held with what the database holds now."""
    symbol = currency_symbol()
    total = sum((expense.amount for expense in stored), Decimal(0))
    return [
        CheckRow("Expenses", str(report.expense_count), str(len(stored))),
        CheckRow(
            "Total",
            format_amount(report.total, symbol),
            format_amount(total, symbol),
        ),
        CheckRow(
            "IDs",
            id_range(report.first_id, report.last_id),
            id_range(
                stored[0].id if stored else None, stored[-1].id if stored else None
            ),
        ),
    ]


def id_range(first: str | None, last: str | None) -> str:
    """Write an ID range as "EXP-0001 to EXP-0042", or "none"."""
    return "none" if first is None else f"{first} to {last}"
