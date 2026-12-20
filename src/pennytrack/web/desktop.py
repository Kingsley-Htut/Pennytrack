"""What the web app can ask of the Mac app when it runs inside it (ADR 0026).

Where this fits: the web layer never imports the desktop package. Instead
the Mac app's shell gives ``create_app()`` a small object with the few Mac
things a page needs, such as the save dialog and Finder, under
``DESKTOP_ACTIONS``, and the app's log file, backups folder and the place of
any 1.0 data under ``LOG_FILE``, ``BACKUPS_FOLDER`` and ``JSON_DATA``. In
browser mode (``pennytrack serve``) all of them are None, and the pages work
as in 2.0.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from flask import current_app

from pennytrack.web.context import database_path

DESKTOP_ACTIONS = "DESKTOP_ACTIONS"
LOG_FILE = "LOG_FILE"
BACKUPS_FOLDER = "BACKUPS_FOLDER"
JSON_DATA = "JSON_DATA"


class DesktopActions(Protocol):
    """The Mac things the pages can ask for. ``desktop.window`` provides them."""

    def choose_save_path(self, suggested_name: str) -> Path | None:
        """Ask where to save a file, with the Mac's save dialog.

        Returns the chosen path, or None if the dialog was cancelled. The
        dialog itself asks before an existing file is replaced.
        """

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        """Ask for a file to open, with the Mac's open dialog.

        ``file_types`` are pywebview's descriptions, such as
        "JSON files (*.json)". Returns the chosen path, or None if cancelled.
        """

    def show_in_finder(self, path: Path) -> None:
        """Open a Finder window: a folder's contents, or a file selected."""


def desktop_actions() -> DesktopActions | None:
    """Return the Mac app's actions, or None in browser mode."""
    return current_app.config.get(DESKTOP_ACTIONS)


def in_app() -> bool:
    """True when the pages are shown in the Mac app's window."""
    return desktop_actions() is not None


@dataclass(frozen=True)
class DataFile:
    """One of PennyTrack's own files or folders, as the pages show it.

    ``key`` is what a "Show in Finder" button sends, so a page can only ever
    ask for one of these, never for a path of its own.
    """

    key: str
    label: str
    path: Path
    button: str


def data_files() -> list[DataFile]:
    """Return the data folder, the database and, in the app, the log file."""
    database = database_path().absolute()
    files = [
        DataFile("folder", "Data folder", database.parent, "Show the data folder"),
        DataFile("database", "Database", database, "Show the database"),
    ]
    log_file = current_app.config.get(LOG_FILE)
    if log_file is not None:
        files.append(DataFile("log", "Log file", log_file, "Show the log file"))
    return files


def backups_folder() -> Path | None:
    """Return the backups folder in the app, or None in browser mode."""
    return current_app.config.get(BACKUPS_FOLDER)


def found_json_data() -> Path | None:
    """Return the data folder's 1.0 data file if the app found one, else None."""
    path = current_app.config.get(JSON_DATA)
    return path if path is not None and path.is_file() else None
