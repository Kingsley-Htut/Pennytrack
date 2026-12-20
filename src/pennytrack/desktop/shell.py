"""The Mac app's shell: start everything in order, show the window, stop it all.

Where this fits (ADR 0026, docs/architecture.md "Launch" and "Quit"): the
shell sits on top of the local server. It holds no business rules. At launch
it starts the app log, prepares the data folder, takes the database's lock,
checks the database, makes the automatic backup if one is due, and starts the
local server with a new launch secret. Then it hands the window the start
address and waits until the window closes. Afterwards, also after any error,
it stops the server and releases the lock.

It is given its window, folders and clock (NFR-22), so the tests run it with
a fake window. It never imports pywebview; only ``desktop.window`` does
(ADR 0027).
"""

import datetime
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pennytrack import __version__
from pennytrack.app_log import AppLogError, start_app_log, stop_app_log
from pennytrack.backup_service import BackupService, local_now
from pennytrack.data_folder import DataFolderError, prepare_data_folder
from pennytrack.lock import (
    HOLDER_APP,
    AlreadyRunningError,
    DatabaseLock,
    LockError,
    acquire_lock,
)
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack.web.desktop import (
    BACKUP_PROBLEM,
    BACKUPS_FOLDER,
    DESKTOP_ACTIONS,
    JSON_DATA,
    LOG_FILE,
    DesktopActions,
)
from pennytrack.web.security import (
    launch_cookie_header,
    launch_path,
    new_launch_secret,
    session_cookie_name,
)
from pennytrack.web.server import LocalServer, ServerNotReadyError

logger = logging.getLogger("pennytrack.desktop")

CANNOT_START = "PennyTrack could not start."
ALREADY_RUNNING = "PennyTrack is already running."
STOPPED_AFTER_ERROR = "PennyTrack stopped because of an error."
NO_LOG = "PennyTrack cannot keep its log file."
NO_AUTOMATIC_BACKUP = "Today's automatic backup was not made."
DATA_NOT_CHANGED = "Your data was not changed."
SEE_THE_LOG = "The details are in the log file."


class Window(Protocol):
    """What the shell needs from a window. ``desktop.window`` is the real one."""

    def show_app(self, start_url: str, log_file: Path | None) -> None:
        """Open the app's window on ``start_url``; return once it has closed.

        ``log_file`` is the app's log, for Help > Show Log File in Finder, or
        None when there is none.
        """

    def show_error(self, title: str, message: str, log_file: Path | None) -> None:
        """Show an error alert; offer to show ``log_file`` in Finder if given."""

    def show_warning(self, title: str, message: str) -> None:
        """Show a warning alert. The app carries on when it is dismissed."""

    def desktop_actions(self) -> DesktopActions:
        """Return the Mac actions the pages can use, such as the save dialog."""


class ServerStartError(Exception):
    """The local server could not start. The message is ready for the alert."""


@dataclass
class _Running:
    """What the shell has started so far, so it can be undone in reverse."""

    lock: DatabaseLock | None = None
    server: LocalServer | None = None
    window_shown: bool = False
    # Why today's automatic backup failed, for the dashboard's banner.
    backup_problem: str | None = None


def run_app(
    window: Window,
    *,
    data_folder: Path | None = None,
    log_folder: Path | None = None,
    clock: Callable[[], datetime.datetime] = local_now,
    ready_timeout: float = 10.0,
    ignored_arguments: Sequence[str] = (),
) -> int:
    """Run PennyTrack in ``window`` until it closes; return the exit code.

    ``data_folder`` and ``log_folder`` default to ~/.pennytrack and
    ~/Library/Logs/PennyTrack. ``ignored_arguments`` are launch arguments
    the app did not know; the log names them. Returns 0 after a normal quit
    and 1 when the app could not start or stopped because of an error, after
    showing an error alert. Everything that was started is stopped before
    the alert.
    """
    log_file = _start_log(window, log_folder)
    try:
        logger.info("PennyTrack %s is starting.", __version__)
        if ignored_arguments:
            logger.info(
                "Ignored launch arguments it does not know: %s",
                " ".join(ignored_arguments),
            )
        running = _Running()
        failure: tuple[str, str, Path | None] | None = None
        try:
            _start_and_show(
                window, running, data_folder, log_file, clock, ready_timeout
            )
        except AlreadyRunningError as exc:
            logger.warning("Another PennyTrack holds the lock (%s).", exc.holder)
            failure = (ALREADY_RUNNING, already_running_message(exc), None)
        except (DataFolderError, LockError, StorageError) as exc:
            logger.error("PennyTrack could not start: %s", exc)
            failure = (CANNOT_START, f"{exc}\n\n{DATA_NOT_CHANGED}", log_file)
        except ServerStartError as exc:
            logger.error("The local server could not start: %s", exc.__cause__)
            failure = (CANNOT_START, str(exc), log_file)
        except Exception:
            logger.exception("Unexpected error.")
            failure = _unexpected_failure(running.window_shown, log_file)
        finally:
            _shut_down(running)
        if failure is not None:
            window.show_error(*failure)
            return 1
        return 0
    finally:
        logger.info("PennyTrack stopped.")
        stop_app_log()


def _start_log(window: Window, log_folder: Path | None) -> Path | None:
    """Start the app log; warn and carry on without it if it cannot be written."""
    try:
        return start_app_log(log_folder)
    except AppLogError as exc:
        window.show_warning(
            NO_LOG,
            f"{exc}\n\nPennyTrack still opens, but problems are not recorded "
            "until this is fixed.",
        )
        return None


def _start_and_show(
    window: Window,
    running: _Running,
    data_folder: Path | None,
    log_file: Path | None,
    clock: Callable[[], datetime.datetime],
    ready_timeout: float,
) -> None:
    """Start everything in the agreed order, then show the window until it closes.

    Each step records what it started in ``running``, so a failure later on
    can be undone.
    """
    report = prepare_data_folder(data_folder)
    if report.created:
        logger.info("Created the data folder %s.", report.folder)
    if report.needs_1_0_import:
        # The welcome page offers to import it (FR-31, FR-32). The empty
        # database made below is what a 1.0 import goes into.
        logger.info("Found PennyTrack 1.0 data and no database.")
    running.lock = acquire_lock(report.database, HOLDER_APP)
    if running.lock.stale:
        logger.warning(
            "The last run of PennyTrack did not quit cleanly. Its lock was "
            "released by macOS and has been taken over."
        )
    check_database(report.database)
    if report.database_exists:
        _back_up_if_due(running, BackupService(report.database, report.backups, clock))
    pages_config = {
        DESKTOP_ACTIONS: window.desktop_actions(),
        LOG_FILE: log_file,
        BACKUPS_FOLDER: report.backups,
        JSON_DATA: report.json_data,
        BACKUP_PROBLEM: running.backup_problem,
    }
    start_url = _start_server(running, report.database, pages_config, ready_timeout)
    running.window_shown = True
    logger.info("Showing the window.")
    window.show_app(start_url, log_file)
    logger.info("The window was closed.")


def check_database(database: Path) -> None:
    """Open the database and check it, as ``pennytrack serve`` does.

    A missing database is created here, on the first run. After that the web
    app never creates it again (ADR 0023). Raises StorageError with a message
    that says what is wrong.
    """
    startup = SqliteExpenseRepository(database)
    startup.check()
    startup.list_all()
    logger.info("Checked the database.")


def _back_up_if_due(running: _Running, service: BackupService) -> None:
    """Make the automatic backup if one is due. A failure is only a warning."""
    try:
        backup = service.back_up_if_due()
    except (StorageError, OSError) as exc:
        logger.error("The automatic backup failed: %s", exc)
        running.backup_problem = (
            f"{NO_AUTOMATIC_BACKUP} {exc} {DATA_NOT_CHANGED} You can make one "
            "with Back up now on the Backups page."
        )
        return
    if backup is not None:
        logger.info("Made the automatic backup %s.", backup.path.name)


def _start_server(
    running: _Running,
    database: Path,
    pages_config: Mapping[str, object],
    ready_timeout: float,
) -> str:
    """Start the local server with a new launch secret; return the start address.

    The secret is kept in memory only. It is never logged (ADR 0026).
    """
    secret = new_launch_secret()
    app = create_app(
        database,
        {
            "LAUNCH_SECRET": secret,
            "CREATE_MISSING_DATABASE": False,
            **pages_config,
        },
    )
    try:
        running.server = LocalServer.open(app, 0)
        port = running.server.port
        # Named after the port, as in serve (ADR 0021). The port is only known
        # once the server holds it, and the name must be set before it starts.
        app.config["SESSION_COOKIE_NAME"] = session_cookie_name(port)
        running.server.start()
        running.server.wait_until_ready(
            ready_timeout, headers=launch_cookie_header(port, secret)
        )
    except (OSError, ServerNotReadyError) as exc:
        raise ServerStartError(_server_problem(exc)) from exc
    logger.info("The local server is ready on port %d.", port)
    return running.server.address + launch_path(secret).removeprefix("/")


def _shut_down(running: _Running) -> None:
    """Stop the server, then release the lock. Never raises: it logs instead."""
    if running.server is not None:
        try:
            running.server.stop()
        except Exception:
            logger.exception("The local server did not stop cleanly.")
    if running.lock is not None:
        try:
            running.lock.release()
        except OSError:
            logger.exception("The lock could not be released cleanly.")


def already_running_message(exc: AlreadyRunningError) -> str:
    """Say what to do when another PennyTrack already uses the database."""
    if exc.holder is None or exc.holder.startswith(HOLDER_APP):
        return (
            "Switch to it in the Dock, or quit it and open PennyTrack again.\n\n"
            f"{DATA_NOT_CHANGED}"
        )
    return (
        f"Another PennyTrack is using your data: {exc.holder}. Quit it first, "
        f"then open PennyTrack again.\n\n{DATA_NOT_CHANGED}"
    )


def _server_problem(exc: Exception) -> str:
    """Explain a local server that could not start."""
    if isinstance(exc, ServerNotReadyError):
        reason = str(exc)
    else:
        reason = (
            "PennyTrack could not start its local server: "
            f"{getattr(exc, 'strerror', None) or exc}."
        )
    return (
        f"{reason}\n\nOpen PennyTrack again. If this keeps happening, restart "
        f"the Mac.\n\n{DATA_NOT_CHANGED}"
    )


def _unexpected_failure(
    window_shown: bool, log_file: Path | None
) -> tuple[str, str, Path | None]:
    """The alert for an error nobody planned for."""
    details = f" {SEE_THE_LOG}" if log_file is not None else ""
    if window_shown:
        return (
            STOPPED_AFTER_ERROR,
            "Something unexpected went wrong. Every change you saved before "
            f"this is kept.{details} Open PennyTrack again to carry on.",
            log_file,
        )
    return (
        CANNOT_START,
        "Something unexpected went wrong while PennyTrack was starting."
        f"{details}\n\n{DATA_NOT_CHANGED}",
        log_file,
    )
