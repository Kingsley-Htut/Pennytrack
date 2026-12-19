"""The Mac app's log file (FR-36, NFR-21).

The app writes events and errors to
``~/Library/Logs/PennyTrack/pennytrack.log``, where Console and Finder can
find it. Nothing depends on a Terminal: there is no output to the screen.
The file rotates at 1 MB and five files are kept, the current one and four
older ones (pennytrack.log.1 to pennytrack.log.4).

The log never holds expense data: no amounts, descriptions or categories.
Code that logs writes its own fixed messages, never user input.

Only the app starts the log. The menu and ``pennytrack serve`` keep printing
to their Terminal, as in 2.0.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "pennytrack"
LOG_FILE_NAME = "pennytrack.log"
MAX_BYTES = 1_000_000
# Older files kept beside the current one: five files in all.
BACKUP_COUNT = 4
LINE_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Local time with its offset from UTC, such as 2026-12-20 02:10:03+1100.
DATE_FORMAT = "%Y-%m-%d %H:%M:%S%z"


class AppLogError(Exception):
    """The log file cannot be written. The message says why."""


def default_log_folder() -> Path:
    """Return the app's log folder, ~/Library/Logs/PennyTrack."""
    return Path.home() / "Library" / "Logs" / "PennyTrack"


def start_app_log(folder: Path | None = None) -> Path:
    """Send PennyTrack's log messages to the rotating log file in ``folder``.

    Creates the folder if needed and returns the log file's path. Calling it
    again replaces the earlier log file handler, so messages are never
    written twice. Raises ``AppLogError`` if the file cannot be opened.
    """
    folder = default_log_folder() if folder is None else folder
    path = folder / LOG_FILE_NAME
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )
    except OSError as exc:
        raise AppLogError(
            f"PennyTrack cannot write its log file {path}: {exc.strerror or exc}."
        ) from exc
    handler.setFormatter(logging.Formatter(LINE_FORMAT, DATE_FORMAT))
    stop_app_log()
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    # Only the file: messages must not also reach a Terminal through the
    # root logger.
    logger.propagate = False
    logger.addHandler(handler)
    return path


def stop_app_log() -> None:
    """Close the log file handler that ``start_app_log()`` added, if any."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            logger.removeHandler(handler)
            handler.close()
    logger.propagate = True
