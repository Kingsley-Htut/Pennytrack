"""The local edition: the Mac app and ``pennytrack serve`` (ADR 0033).

It keeps everything in one SQLite database on this computer. In the Mac app it
adds the sections and messages that only make sense there; whether the pages
run in the app is asked at each request (``web/desktop.py``).
"""

from collections.abc import Sequence
from typing import Any

from flask import current_app, flash, redirect, url_for
from flask.typing import ResponseReturnValue

from pennytrack.complete_export import EditionPart
from pennytrack.csv_import import ImportPlan
from pennytrack.export import DEFAULT_EXPORT_NAME, write_export_file
from pennytrack.export import export_expenses as write_export
from pennytrack.import_service import ImportResult, run_import
from pennytrack.models import Expense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.context import database_path
from pennytrack.web.desktop import (
    backup_problem,
    desktop_actions,
    found_json_data,
    in_app,
)
from pennytrack.web.desktop_pages import app_settings, welcome_due
from pennytrack.web.downloads import csv_download, json_download
from pennytrack.web.edition import PageWarning, Storage
from pennytrack.web.errors import (
    APP_SERVER_ERROR_MESSAGE,
    EXPIRED_FORM_MESSAGE,
    SERVER_ERROR_MESSAGE,
)
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts


class LocalEdition:
    """PennyTrack for one person on their own computer."""

    footer = (
        "PennyTrack runs on this computer. Your data stays in a local database file."
    )
    plain_number_places = "CSV files, the JSON API and the terminal menu"
    everything_adds = None
    import_promise = (
        "PennyTrack copies your database next to itself first. Then either every row "
        "is imported or none is."
    )
    expired_form_message = EXPIRED_FORM_MESSAGE
    preview_gone_message = (
        "This preview is no longer available, so nothing was imported. A preview "
        "can be imported once, within an hour, while PennyTrack keeps running. "
        "Choose the file again to preview it."
    )
    settings_template = "settings_local.html"
    import_template = "import_1_0_section.html"

    def open_storage(self) -> Storage:
        """Open the SQLite database.

        Under "pennytrack serve", CREATE_MISSING_DATABASE is False: the
        database was made before the server started, so a missing one is
        reported and never replaced by an empty one (ADR 0023).
        """
        create = current_app.config["CREATE_MISSING_DATABASE"]
        return SqliteExpenseRepository(database_path(), create=create)

    def server_error_message(self) -> str:
        """Point to the log file in the app, or to the Terminal window."""
        return APP_SERVER_ERROR_MESSAGE if in_app() else SERVER_ERROR_MESSAGE

    def logs_errors_privately(self) -> bool:
        """The app's log holds no expense data; the Terminal shows everything."""
        return in_app()

    def shows_navigation(self) -> bool:
        """Always: there is no account to sign in to."""
        return True

    def start_page(self) -> str | None:
        """Show a new user of the Mac app the welcome page first (FR-31)."""
        return url_for("desktop_pages.welcome") if welcome_due() else None

    def dashboard_warnings(self) -> tuple[PageWarning, ...]:
        """Warn when today's automatic backup failed."""
        problem = backup_problem()
        if problem is None:
            return ()
        backups = url_for("backups.backups_page")
        return (PageWarning(problem, backups, "Go to Backups"),)

    def page_parts(self) -> None:
        """Nothing: the pages look as before 4.0."""
        return None

    def settings_page(self) -> None:
        """The shared Settings page is the right one."""
        return None

    def import_drafts(self, kind: str = "csv") -> ImportDrafts:
        """Return the app's own store, in memory (ADR 0017)."""
        return current_app.extensions[EXTENSION_KEY]

    def settings_context(self) -> dict[str, Any]:
        """Return where the data is and, in the app, its files and backups."""
        database = database_path().absolute()
        return {
            "data_folder": database.parent,
            "database_file": database,
            **app_settings(),
        }

    def import_context(self) -> dict[str, Any]:
        """Return whether the 1.0 import is offered, and any 1.0 data found."""
        return {"in_app": in_app(), "found_1_0": found_json_data()}

    def api_settings(self) -> dict[str, str | None]:
        """Say where the database is."""
        return {"database": str(database_path().absolute())}

    def api_import_result(self, result: ImportResult) -> dict[str, Any]:
        """Say where the database was copied to before the import."""
        return {"backup": None if result.backup is None else str(result.backup.path)}

    def send_export(self, expenses: Sequence[Expense]) -> ResponseReturnValue:
        """Download the file, or save it with the Mac's dialog in the app (FR-33).

        The app's window cannot download files, so the app writes it itself.
        Cancelling the dialog goes back to the page and saves nothing. The
        file is written in full before it replaces anything (export.py), so a
        failure leaves no half-written file.
        """
        actions = desktop_actions()
        if actions is None:
            return csv_download(expenses)
        path = actions.choose_save_path(DEFAULT_EXPORT_NAME)
        if path is not None:
            count = write_export(path, expenses, overwrite=True)
            noun = "expense" if count == 1 else "expenses"
            flash(f"Exported {count} {noun} to {path}.", "success")
        return redirect(url_for("pages.import_export"), code=303)

    def complete_export_part(self) -> EditionPart:
        """There is no account and no time zone here."""
        return EditionPart("Mac")

    def send_everything(self, content: bytes, name: str) -> ResponseReturnValue:
        """Download the file, or save it with the Mac's dialog in the app."""
        actions = desktop_actions()
        if actions is None:
            return json_download(content, name)
        path = actions.choose_save_path(name)
        if path is not None:
            write_export_file(path, content, overwrite=True)
            flash(f"Everything was saved to {path}.", "success")
        return redirect(url_for("pages.import_export"), code=303)

    def begin_file(self) -> None:
        """Do nothing: there are no limits on somebody's own computer."""

    def begin_export(self) -> None:
        """Do nothing."""

    def check_text(self, field: str, text: str) -> None:
        """Accept every text that the usual rules accept."""

    def check_room(self, storage: Storage, new: int) -> None:
        """Do nothing."""

    def begin_import(self, storage: Storage) -> None:
        """Do nothing, as before 4.0."""

    def import_expenses(
        self, storage: Storage, plan: ImportPlan, *, include_duplicates: bool
    ) -> ImportResult:
        """Copy the database first, then save every row or none (FR-20)."""
        return run_import(
            storage, database_path(), plan, include_duplicates=include_duplicates
        )

    def checks_versions(self) -> bool:
        """False: the JSON API works as before 4.0."""
        return False

    def new_form_code(self) -> str | None:
        """None: one person on one computer, as before 4.0."""
        return None

    def use_form_code(self, storage: Storage, code: str) -> None:
        """Do nothing: this edition's forms have no code."""

    def expense_stamp(self, storage: Storage, expense_id: str) -> str | None:
        """None: the last change is kept, as before 4.0."""
        return None
