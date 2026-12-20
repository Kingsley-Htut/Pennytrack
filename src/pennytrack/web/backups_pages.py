"""The Backups page: back up now, the list of backups, restore (FR-34, FR-35).

Where this fits: the pages over ``BackupService`` (backup_service.py, Step
11). The Mac app holds the database's lock the whole time it runs, which is
what a restore needs. Only in the app: browser mode makes no automatic
backups and keeps the 2.0 pages.

A restore never takes a path from the page. A listed backup is named by its
file name, which must be one of the backups listed; a file chosen with the
open dialog is kept by the app. The confirmation page sends the SHA-256 of
what it showed, so a backup that changed in between is shown again instead
of restored.
"""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from pennytrack.backup_service import (
    KEEP,
    Backup,
    BackupError,
    BackupKind,
    BackupService,
    DatabaseSummary,
    RestoreRefusedError,
    check_backup,
)
from pennytrack.json_migration import file_sha256
from pennytrack.repository import StorageError
from pennytrack.web.context import currency_symbol, database_path, expense_service
from pennytrack.web.desktop import (
    backups_folder,
    chosen,
    clear_backup_problem,
    desktop_actions,
)
from pennytrack.web.formatting import format_amount, size_label, time_label

backups = Blueprint("backups", __name__)

# pywebview allows only letters, digits and spaces in the description.
BACKUP_FILE_TYPES = ("PennyTrack backups (*.db)",)
CHOSEN_KEY = "pennytrack_restore_choice"
FROM_FILE = "file"
KIND_WORDS = {
    BackupKind.AUTOMATIC: "Automatic",
    BackupKind.MANUAL: "Manual",
    BackupKind.SAFETY: "Safety",
    BackupKind.IMPORT: "Import",
}
CHANGED_SINCE_CHECK = (
    "The backup changed after it was checked, so nothing was restored. Check "
    "it again below."
)


@dataclass(frozen=True)
class BackupRow:
    """One backup as the table shows it."""

    name: str
    kind: str
    made: str
    size: str


def service() -> BackupService:
    """Return the backup service for this request's database."""
    folder = backups_folder()
    if desktop_actions() is None or folder is None:
        abort(404)
    return BackupService(database_path().absolute(), folder)


def backup_rows(found: list[Backup]) -> list[BackupRow]:
    return [
        BackupRow(
            backup.path.name,
            KIND_WORDS[backup.kind],
            time_label(backup.made),
            size_label(backup.size),
        )
        for backup in found
    ]


def render_backups(error: str | None = None, status: int = 200) -> ResponseReturnValue:
    """Render the Backups page, with an error banner if ``error`` is given."""
    found = service().list_backups()
    page = render_template(
        "backups.html",
        rows=backup_rows(found),
        error=error,
        automatic_kept=KEEP[BackupKind.AUTOMATIC],
        safety_kept=KEEP[BackupKind.SAFETY],
        folder=backups_folder(),
    )
    return page, status


@backups.get("/backups")
def backups_page() -> ResponseReturnValue:
    """List every backup, newest first, with "Back up now" (FR-34)."""
    return render_backups()


@backups.post("/backups/now")
def back_up_now() -> ResponseReturnValue:
    """Make a manual backup, which is never deleted automatically."""
    try:
        made = service().back_up(BackupKind.MANUAL)
    except BackupError as error:
        return render_backups(str(error), 500)
    clear_backup_problem()
    flash(f"Backed up your data to {made.path.name}.", "success")
    return redirect(url_for("backups.backups_page"), code=303)


@backups.post("/backups/choose")
def choose_file() -> ResponseReturnValue:
    """Ask for a backup file with the Mac's open dialog, then check it."""
    actions = desktop_actions()
    if actions is None:
        abort(404)
    path = actions.choose_open_path(BACKUP_FILE_TYPES)
    if path is None:
        return redirect(url_for("backups.backups_page"), code=303)
    chosen(CHOSEN_KEY).set(path)
    return redirect(url_for("backups.confirm", backup=FROM_FILE), code=303)


@backups.get("/backups/restore")
def confirm() -> ResponseReturnValue:
    """Check a backup and ask whether to replace the current data with it."""
    name = request.args.get("backup", "")
    path, kind, made = find_backup(name)
    try:
        summary = check_backup(path)
        sha256 = file_sha256(path)
    except StorageError as error:
        message = f"{error} Nothing was changed."
        return render_backups(message, 400)
    return render_confirm(name, path, kind, made, summary, sha256)


@backups.post("/backups/restore")
def restore() -> ResponseReturnValue:
    """Replace the current data with the checked backup (FR-35)."""
    name = request.form.get("backup", "")
    path, kind, made = find_backup(name)
    try:
        current = file_sha256(path)
    except StorageError as error:
        return render_backups(f"{error} Nothing was changed.", 400)
    if not request.form.get("sha256", "") == current:
        try:
            summary = check_backup(path)
        except StorageError as error:
            return render_backups(f"{error} Nothing was changed.", 409)
        return render_confirm(
            name,
            path,
            kind,
            made,
            summary,
            current,
            notice=CHANGED_SINCE_CHECK,
            status=409,
        )
    try:
        result = service().restore(path)
    except RestoreRefusedError as error:
        return render_backups(f"{error} Nothing was changed.", 400)
    except StorageError as error:
        return render_backups(str(error), 500)
    if name == FROM_FILE:
        chosen(CHOSEN_KEY).clear()
    now = result.now
    message = (
        f"Restored the backup. You now have {count_words(now.expense_count)}, "
        f"{format_amount(now.total, currency_symbol())} in all."
    )
    if result.safety_backup is not None:
        message += (
            f" Your data from before is in the safety backup "
            f"{result.safety_backup.path.name}; restore it to undo this."
        )
    flash(message, "success")
    return redirect(url_for("backups.backups_page"), code=303)


def find_backup(name: str) -> tuple[Path, str, str]:
    """Return a backup's path, kind and time from its name in the list.

    ``FROM_FILE`` names the file chosen with the open dialog. Anything else
    must be the file name of a listed backup, or the request is refused.
    """
    if name == FROM_FILE:
        path = chosen(CHOSEN_KEY).get()
        if path is None:
            abort(404)
        return path, "Chosen file", "not known"
    for backup in service().list_backups():
        if backup.path.name == name:
            return backup.path, KIND_WORDS[backup.kind], time_label(backup.made)
    abort(404)


def render_confirm(
    name: str,
    path: Path,
    kind: str,
    made: str,
    summary: DatabaseSummary,
    sha256: str,
    *,
    notice: str | None = None,
    status: int = 200,
) -> ResponseReturnValue:
    """Show the backup next to the current data, and ask before replacing."""
    symbol = currency_symbol()
    current = expense_service().list_expenses()
    current_total = sum((expense.amount for expense in current), Decimal(0))
    page = render_template(
        "restore.html",
        name=name,
        path=path,
        kind=kind,
        made=made,
        backup_count=count_words(summary.expense_count),
        backup_total=format_amount(summary.total, symbol),
        current_count=count_words(len(current)),
        current_total=format_amount(current_total, symbol),
        sha256=sha256,
        notice=notice,
    )
    return page, status


def count_words(count: int) -> str:
    """Return "1 expense" or "12 expenses"."""
    return f"{count} expense" if count == 1 else f"{count} expenses"
