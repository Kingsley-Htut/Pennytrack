"""Tests for the Mac app's shell: startup, the window, shutdown (ADR 0026).

The shell is given a fake window (ADR 0027), so these run on Linux and in CI.
Everything else is real: the data folder, the lock, the database, the
automatic backup, the app log and the local server on a free port, used over
real HTTP the way the window uses it. Every folder is in pytest's
``tmp_path``, and HOME points there too, so nothing can reach ~/.pennytrack
or ~/Library/Logs.

The few tests that need the real pywebview or PyObjC are skipped where they
are not installed, so they run on the owner's Mac only.
"""

import datetime
import errno
import http.cookiejar
import inspect
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from markupsafe import escape

from pennytrack.app_log import LOG_FILE_NAME
from pennytrack.backup_service import BackupKind, BackupService
from pennytrack.desktop import __main__ as desktop_main
from pennytrack.desktop import window as desktop_window
from pennytrack.desktop.shell import (
    ALREADY_RUNNING,
    CANNOT_START,
    DATA_NOT_CHANGED,
    NO_AUTOMATIC_BACKUP,
    NO_LOG,
    STOPPED_AFTER_ERROR,
    run_app,
)
from pennytrack.lock import (
    HOLDER_SERVE,
    AlreadyRunningError,
    acquire_lock,
    lock_path_for,
)
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.security import LAUNCH_PATH_PREFIX
from pennytrack.web.server import HOST, LocalServer, ServerNotReadyError

MELBOURNE = datetime.timezone(datetime.timedelta(hours=11))
NOW = datetime.datetime(2026, 12, 20, 9, 30, tzinfo=MELBOURNE)


def fixed_clock() -> datetime.datetime:
    """The same Sunday morning in Melbourne for every test."""
    return NOW


class FakeSaveDialog:
    """Stands in for the window's save dialog: answers with ``answer``."""

    def __init__(self) -> None:
        self.answer: Path | None = None

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return self.answer


class FakeWindow:
    """Stands in for the real window. ``during`` runs while it is "open"."""

    def __init__(self, during: Callable[[str], None] | None = None) -> None:
        self.files = FakeSaveDialog()
        self.opened: list[str] = []
        self.log_files: list[Path | None] = []
        self.errors: list[tuple[str, str, Path | None]] = []
        self.warnings: list[tuple[str, str]] = []
        self._during = during

    def show_app(self, start_url: str, log_file: Path | None) -> None:
        self.opened.append(start_url)
        self.log_files.append(log_file)
        if self._during is not None:
            self._during(start_url)

    def show_error(self, title: str, message: str, log_file: Path | None) -> None:
        self.errors.append((title, message, log_file))

    def show_warning(self, title: str, message: str) -> None:
        self.warnings.append((title, message))

    def desktop_actions(self) -> FakeSaveDialog:
        return self.files


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point HOME at a temporary folder, so a mistake cannot reach real data."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    return fake_home


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """The data folder the app is pointed at. It does not exist yet."""
    return tmp_path / "data"


@pytest.fixture
def logs(tmp_path: Path) -> Path:
    """The folder for the app's log."""
    return tmp_path / "logs"


def run(window: FakeWindow, data: Path, logs: Path, **options: object) -> int:
    """Run the app with the test folders and the fixed clock."""
    return run_app(
        window, data_folder=data, log_folder=logs, clock=fixed_clock, **options
    )


def window_opener() -> urllib.request.OpenerDirector:
    """Return an HTTP client that keeps cookies, as the window does."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    )


def visit(
    url: str, opener: urllib.request.OpenerDirector | None = None
) -> tuple[str, int, str]:
    """Open ``url`` as the window does, keeping cookies across the redirect.

    Returns the final address, the status and the page.
    """
    opener = window_opener() if opener is None else opener
    with opener.open(url, timeout=5) as reply:
        return reply.geturl(), reply.status, reply.read().decode("utf-8")


def port_of(start_url: str) -> int:
    """Return the port in the start address."""
    port = urlsplit(start_url).port
    assert port is not None
    return port


def accepts_connections(port: int) -> bool:
    """True if something is listening on 127.0.0.1 at ``port``."""
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


def log_text(logs: Path) -> str:
    """Return the app log written by the run."""
    return (logs / LOG_FILE_NAME).read_text(encoding="utf-8")


def lock_is_free(database: Path) -> bool:
    """True if the database's lock can be taken and was released cleanly."""
    try:
        lock = acquire_lock(database, "the tests")
    except AlreadyRunningError:
        return False
    with lock:
        return not lock.stale


# --- A normal launch and quit ---


def test_the_window_opens_the_start_address_on_a_free_port(
    data: Path, logs: Path
) -> None:
    window = FakeWindow()
    assert run(window, data, logs) == 0
    (start_url,) = window.opened
    parts = urlsplit(start_url)
    assert parts.scheme == "http"
    assert parts.hostname == HOST
    assert parts.port and parts.port > 0
    assert parts.path.startswith(LAUNCH_PATH_PREFIX)
    assert len(parts.path.removeprefix(LAUNCH_PATH_PREFIX)) >= 32
    assert window.log_files == [logs / LOG_FILE_NAME]
    assert window.errors == []
    assert window.warnings == []


def test_the_window_gets_the_welcome_page_on_the_first_run(
    data: Path, logs: Path
) -> None:
    seen: list[tuple[str, int, str]] = []

    def use_the_app(start_url: str) -> None:
        seen.append(visit(start_url))

    assert run(FakeWindow(use_the_app), data, logs) == 0
    ((final_url, status, page),) = seen
    assert status == 200
    assert urlsplit(final_url).path == "/welcome"
    assert "Welcome to PennyTrack" in page
    assert "Show the database in Finder" in page


def test_the_window_gets_the_dashboard_once_there_are_expenses(
    data: Path, logs: Path
) -> None:
    data.mkdir()
    SqliteExpenseRepository(data / "pennytrack.db").add_many(
        [
            NewExpense(
                date=datetime.date(2026, 12, 1),
                amount=Decimal("4.50"),
                category="Food",
                description="Tea",
            )
        ]
    )
    seen: list[tuple[str, int, str]] = []

    def use_the_app(start_url: str) -> None:
        seen.append(visit(start_url))

    assert run(FakeWindow(use_the_app), data, logs) == 0
    ((final_url, _, page),) = seen
    assert urlsplit(final_url).path == "/"
    assert "Dashboard" in page


def test_settings_in_the_window_show_the_log_file_and_backups_folder(
    data: Path, logs: Path
) -> None:
    pages: list[str] = []

    def open_settings(start_url: str) -> None:
        opener = window_opener()
        visit(start_url, opener)
        home = f"http://{HOST}:{port_of(start_url)}"
        pages.append(visit(f"{home}/settings", opener)[2])

    assert run(FakeWindow(open_settings), data, logs) == 0
    assert str(logs / LOG_FILE_NAME) in pages[0]
    assert str(data / "backups") in pages[0]
    assert 'id="report-a-problem"' in pages[0]


def test_a_request_without_the_window_cookie_is_refused(data: Path, logs: Path) -> None:
    refused: list[int] = []

    def try_from_another_program(start_url: str) -> None:
        with pytest.raises(urllib.error.HTTPError) as caught:
            visit(f"http://{HOST}:{port_of(start_url)}/")
        refused.append(caught.value.code)

    assert run(FakeWindow(try_from_another_program), data, logs) == 0
    assert refused == [403]


def test_export_in_the_window_saves_where_the_dialog_says(
    data: Path, logs: Path, tmp_path: Path
) -> None:
    target = tmp_path / "exported.csv"
    pages: list[str] = []

    def export_from_the_window(start_url: str) -> None:
        opener = window_opener()
        visit(start_url, opener)
        home = f"http://{HOST}:{port_of(start_url)}"
        pages.append(visit(f"{home}/import-export/export", opener)[2])

    window = FakeWindow(export_from_the_window)
    window.files.answer = target
    assert run(window, data, logs) == 0
    assert target.read_text(encoding="utf-8-sig").startswith("id,date,amount")
    assert f"Exported 0 expenses to {target}." in pages[0]


def test_quitting_stops_the_server_and_releases_the_lock(
    data: Path, logs: Path
) -> None:
    while_open: list[bool] = []

    def check_while_open(start_url: str) -> None:
        while_open.append(accepts_connections(port_of(start_url)))
        while_open.append(lock_is_free(data / "pennytrack.db"))

    window = FakeWindow(check_while_open)
    assert run(window, data, logs) == 0
    assert while_open == [True, False]
    assert not accepts_connections(port_of(window.opened[0]))
    assert lock_is_free(data / "pennytrack.db")
    assert lock_path_for(data / "pennytrack.db").read_text(encoding="utf-8") == ""


def test_the_first_run_creates_the_data_folder_and_database(
    data: Path, logs: Path
) -> None:
    assert run(FakeWindow(), data, logs) == 0
    assert (data / "pennytrack.db").is_file()
    assert "Created the data folder" in log_text(logs)


def test_the_log_records_the_launch_but_never_the_secret(
    data: Path, logs: Path
) -> None:
    window = FakeWindow(visit)
    assert run(window, data, logs) == 0
    secret = urlsplit(window.opened[0]).path.removeprefix(LAUNCH_PATH_PREFIX)
    text = log_text(logs)
    assert "is starting." in text
    assert "The local server is ready on port" in text
    assert "The window was closed." in text
    assert text.rstrip().endswith("PennyTrack stopped.")
    assert secret not in text


def test_a_new_secret_and_port_at_each_launch(data: Path, logs: Path) -> None:
    first, second = FakeWindow(), FakeWindow()
    assert run(first, data, logs) == 0
    assert run(second, data, logs) == 0
    assert not first.opened[0] == second.opened[0]


# --- Automatic backups at launch ---


def automatic_backups(data: Path) -> list[Path]:
    service = BackupService(data / "pennytrack.db", data / "backups", fixed_clock)
    return [backup.path for backup in service.list_backups(BackupKind.AUTOMATIC)]


def test_no_automatic_backup_of_a_database_made_by_this_launch(
    data: Path, logs: Path
) -> None:
    assert run(FakeWindow(), data, logs) == 0
    assert automatic_backups(data) == []


def test_one_automatic_backup_a_day(data: Path, logs: Path) -> None:
    run(FakeWindow(), data, logs)
    assert run(FakeWindow(), data, logs) == 0
    assert len(automatic_backups(data)) == 1
    assert run(FakeWindow(), data, logs) == 0
    assert len(automatic_backups(data)) == 1
    assert "Made the automatic backup" in log_text(logs)


def test_a_failed_automatic_backup_is_a_dashboard_warning(
    data: Path, logs: Path
) -> None:
    data.mkdir()
    SqliteExpenseRepository(data / "pennytrack.db").add_many(
        [
            NewExpense(
                date=datetime.date(2026, 12, 1),
                amount=Decimal("4.50"),
                category="Food",
                description="Tea",
            )
        ]
    )
    # A file where the backups folder should be, so no backup can be made.
    (data / "backups").write_text("not a folder", encoding="utf-8")
    pages: list[str] = []

    def look(start_url: str) -> None:
        pages.append(visit(start_url)[2])

    window = FakeWindow(look)
    assert run(window, data, logs) == 0
    assert window.warnings == []
    assert "banner-warning" in pages[0]
    assert str(escape(NO_AUTOMATIC_BACKUP)) in pages[0]
    assert "Go to Backups" in pages[0]
    assert "The automatic backup failed" in log_text(logs)


# --- The log file ---


def test_a_log_that_cannot_be_written_is_a_warning_and_the_app_opens(
    data: Path, tmp_path: Path
) -> None:
    not_a_folder = tmp_path / "logs"
    not_a_folder.write_text("a file, not a folder", encoding="utf-8")
    window = FakeWindow()
    assert run(window, data, not_a_folder) == 0
    ((title, message),) = window.warnings
    assert title == NO_LOG
    assert "still opens" in message
    assert len(window.opened) == 1
    assert window.log_files == [None]


# --- A second launch ---


def test_a_second_launch_says_already_running_and_changes_nothing(
    data: Path, logs: Path, tmp_path: Path
) -> None:
    second = FakeWindow()
    results: list[int] = []

    def launch_again(start_url: str) -> None:
        results.append(run(second, data, tmp_path / "second-logs"))

    first = FakeWindow(launch_again)
    assert run(first, data, logs) == 0
    assert results == [1]
    assert second.opened == []
    ((title, message, log_file),) = second.errors
    assert title == ALREADY_RUNNING
    assert "Dock" in message
    assert DATA_NOT_CHANGED in message
    assert log_file is None


def test_another_pennytrack_holding_the_lock_is_named(data: Path, logs: Path) -> None:
    data.mkdir()
    window = FakeWindow()
    with acquire_lock(data / "pennytrack.db", HOLDER_SERVE):
        assert run(window, data, logs) == 1
        # The shell must not release a lock it never had.
        assert not lock_is_free(data / "pennytrack.db")
    assert window.opened == []
    ((title, message, _),) = window.errors
    assert title == ALREADY_RUNNING
    assert "pennytrack serve" in message


def test_a_stale_lock_after_a_crash_is_taken_over(data: Path, logs: Path) -> None:
    data.mkdir()
    lock_path_for(data / "pennytrack.db").write_text(
        "the PennyTrack app, process 99999\n", encoding="utf-8"
    )
    window = FakeWindow()
    assert run(window, data, logs) == 0
    assert len(window.opened) == 1
    assert "did not quit cleanly" in log_text(logs)


# --- Startup failures ---


def test_1_0_data_without_a_database_opens_on_the_welcome_page(
    data: Path, logs: Path
) -> None:
    data.mkdir()
    json_data = data / "expenses.json"
    json_data.write_text('{"version": 1, "expenses": []}', encoding="utf-8")
    pages: list[str] = []

    def look(start_url: str) -> None:
        pages.append(visit(start_url)[2])

    window = FakeWindow(look)
    assert run(window, data, logs) == 0
    assert window.errors == []
    assert "Data from PennyTrack 1.0 was found" in pages[0]
    assert "Import it now" in pages[0]
    # The empty database a 1.0 import goes into; the JSON file is untouched.
    assert (data / "pennytrack.db").is_file()
    assert json_data.read_text(encoding="utf-8") == '{"version": 1, "expenses": []}'
    assert "Found PennyTrack 1.0 data" in log_text(logs)


def test_a_data_folder_that_is_a_file_stops_the_app(data: Path, logs: Path) -> None:
    data.write_text("a file, not a folder", encoding="utf-8")
    window = FakeWindow()
    assert run(window, data, logs) == 1
    ((title, message, _),) = window.errors
    assert title == CANNOT_START
    assert "is a file, not a folder" in message
    assert data.read_text(encoding="utf-8") == "a file, not a folder"


def test_a_damaged_database_stops_the_app_and_is_not_changed(
    data: Path, logs: Path
) -> None:
    data.mkdir()
    database = data / "pennytrack.db"
    junk = b"this is not a SQLite database " * 40
    database.write_bytes(junk)
    window = FakeWindow()
    assert run(window, data, logs) == 1
    assert window.opened == []
    ((title, message, _),) = window.errors
    assert title == CANNOT_START
    assert "damaged" in message
    assert database.read_bytes() == junk
    assert lock_is_free(database)
    assert "could not start" in log_text(logs)


def test_a_server_that_never_answers_stops_the_app(
    data: Path, logs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[LocalServer] = []
    real_start = LocalServer.start

    def start(self: LocalServer) -> None:
        started.append(self)
        real_start(self)

    def never_ready(self: LocalServer, *args: object, **kwargs: object) -> None:
        raise ServerNotReadyError(
            "PennyTrack's local server did not answer within 10 seconds."
        )

    monkeypatch.setattr(LocalServer, "start", start)
    monkeypatch.setattr(LocalServer, "wait_until_ready", never_ready)
    window = FakeWindow()
    assert run(window, data, logs) == 1
    assert window.opened == []
    ((title, message, _),) = window.errors
    assert title == CANNOT_START
    assert "did not answer within 10 seconds" in message
    assert DATA_NOT_CHANGED in message
    (server,) = started
    assert not accepts_connections(server.port)
    assert lock_is_free(data / "pennytrack.db")


def test_a_port_that_cannot_be_opened_stops_the_app(
    data: Path, logs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot_open(app: object, port: int) -> LocalServer:
        raise OSError(errno.EADDRNOTAVAIL, "Can't assign requested address")

    monkeypatch.setattr(LocalServer, "open", cannot_open)
    window = FakeWindow()
    assert run(window, data, logs) == 1
    ((title, message, _),) = window.errors
    assert title == CANNOT_START
    assert "could not start its local server: Can't assign requested address" in (
        message
    )
    assert lock_is_free(data / "pennytrack.db")


def test_an_error_in_the_window_still_stops_everything(data: Path, logs: Path) -> None:
    def crash(start_url: str) -> None:
        raise RuntimeError("the window broke")

    window = FakeWindow(crash)
    assert run(window, data, logs) == 1
    ((title, message, log_file),) = window.errors
    assert title == STOPPED_AFTER_ERROR
    assert "log file" in message
    assert log_file == logs / LOG_FILE_NAME
    assert not accepts_connections(port_of(window.opened[0]))
    assert lock_is_free(data / "pennytrack.db")
    text = log_text(logs)
    assert "Traceback" in text and "the window broke" in text
    assert text.rstrip().endswith("PennyTrack stopped.")


def test_an_unexpected_startup_error_without_a_log_does_not_mention_it(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise ValueError("unexpected")

    monkeypatch.setattr("pennytrack.desktop.shell.create_app", broken)
    not_a_folder = tmp_path / "logs"
    not_a_folder.write_text("a file", encoding="utf-8")
    window = FakeWindow()
    assert run(window, data, not_a_folder) == 1
    ((title, message, log_file),) = window.errors
    assert title == CANNOT_START
    assert "log file" not in message
    assert log_file is None
    assert lock_is_free(data / "pennytrack.db")


# --- python -m pennytrack.desktop ---


def test_main_uses_the_data_folder_given(data: Path, home: Path) -> None:
    window = FakeWindow()
    assert desktop_main.main(["--data-folder", str(data)], window=window) == 0
    assert (data / "pennytrack.db").is_file()
    assert not (home / ".pennytrack").exists()
    assert (home / "Library" / "Logs" / "PennyTrack" / LOG_FILE_NAME).is_file()


def test_main_makes_a_relative_data_folder_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert desktop_main.main(["--data-folder", "relative"], window=FakeWindow()) == 0
    assert (tmp_path / "relative" / "pennytrack.db").is_file()


def test_main_defaults_to_the_home_data_folder(home: Path) -> None:
    assert desktop_main.main([], window=FakeWindow()) == 0
    assert (home / ".pennytrack" / "pennytrack.db").is_file()


def test_main_explains_its_option() -> None:
    assert "--data-folder" in desktop_main.build_parser().format_help()


# --- Imports (ADR 0027) ---


def test_only_the_window_module_imports_pywebview_and_only_when_used() -> None:
    code = (
        "import sys\n"
        "import pennytrack, pennytrack.web, pennytrack.desktop\n"
        "import pennytrack.desktop.shell, pennytrack.desktop.window\n"
        "import pennytrack.desktop.__main__\n"
        "names = ('webview', 'objc', 'AppKit', 'WebKit')\n"
        "print(','.join(name for name in names if name in sys.modules))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""


# --- The real window's own logic, with stand-ins for pywebview ---


class FakeEvents:
    def __init__(self) -> None:
        self.closed = threading.Event()


class FakeWebviewWindow:
    """Stands in for a pywebview window: counts show() and destroy()."""

    def __init__(self) -> None:
        self.events = FakeEvents()
        self.shown = 0
        self.destroyed = 0

    def show(self) -> None:
        self.shown += 1

    def destroy(self) -> None:
        self.destroyed += 1


def test_the_window_is_shown_once_when_its_page_loads() -> None:
    fake = FakeWebviewWindow()
    reveal = desktop_window._Reveal(fake)
    reveal.now()
    reveal.now()
    reveal.at_the_latest()
    assert fake.shown == 1


def test_the_window_is_shown_at_the_latest_if_the_page_never_loads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(desktop_window, "SHOW_AT_LATEST", 0.01)
    fake = FakeWebviewWindow()
    desktop_window._Reveal(fake).at_the_latest()
    assert fake.shown == 1


def test_a_closed_window_is_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop_window, "SHOW_AT_LATEST", 0.01)
    fake = FakeWebviewWindow()
    reveal = desktop_window._Reveal(fake)
    reveal.cancel()
    reveal.at_the_latest()
    reveal.now()
    assert fake.shown == 0


def test_closing_or_quitting_closes_the_window_itself() -> None:
    fake = FakeWebviewWindow()
    on_closing = desktop_window._close_cleanly(fake)
    assert inspect.signature(on_closing).parameters == {}
    assert on_closing() is False
    assert fake.destroyed == 1


def test_the_window_has_the_agreed_sizes() -> None:
    assert desktop_window.TITLE == "PennyTrack"
    assert desktop_window.FIRST_SIZE == (1200, 800)
    assert desktop_window.MIN_SIZE == (800, 600)


@pytest.fixture
def alerts(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, list[str]]]:
    """Record the alerts the real window would show; press the last button."""
    shown: list[tuple[str, str, list[str]]] = []

    def alert(title: str, message: str, buttons: list[str], *, critical: bool) -> int:
        shown.append((title, message, buttons))
        return len(buttons) - 1

    monkeypatch.setattr(desktop_window, "_alert", alert)
    return shown


def test_an_error_alert_offers_the_log_file_when_there_is_one(
    alerts: list[tuple[str, str, list[str]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_file = tmp_path / LOG_FILE_NAME
    log_file.write_text("", encoding="utf-8")
    found: list[Path] = []
    monkeypatch.setattr(desktop_window, "_show_in_finder", found.append)
    desktop_window.PyWebviewWindow().show_error("Title", "Message", log_file)
    assert alerts == [("Title", "Message", ["Quit", "Show Log File"])]
    assert found == [log_file]


def test_an_error_alert_without_a_log_file_only_quits(
    alerts: list[tuple[str, str, list[str]]], tmp_path: Path
) -> None:
    window = desktop_window.PyWebviewWindow()
    window.show_error("Title", "Message", None)
    window.show_error("Title", "Message", tmp_path / "missing.log")
    assert [buttons for _, _, buttons in alerts] == [["Quit"], ["Quit"]]


def test_a_warning_alert_has_an_ok_button(
    alerts: list[tuple[str, str, list[str]]],
) -> None:
    desktop_window.PyWebviewWindow().show_warning("Title", "Message")
    assert alerts == [("Title", "Message", ["OK"])]


# --- The installed toolkit (skipped where it is not installed) ---


def test_installed_pywebview_has_what_the_window_uses() -> None:
    webview = pytest.importorskip("webview")
    window_options = inspect.signature(webview.create_window).parameters
    for name in ("url", "width", "height", "min_size", "hidden", "text_select"):
        assert name in window_options, name
    assert "private_mode" in inspect.signature(webview.start).parameters
    assert webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is True


def test_installed_appkit_has_what_the_alerts_use() -> None:
    appkit = pytest.importorskip("AppKit")
    for name in (
        "NSAlert",
        "NSAlertFirstButtonReturn",
        "NSAlertStyleCritical",
        "NSAlertStyleWarning",
        "NSApplication",
        "NSApplicationActivationPolicyRegular",
        "NSURL",
        "NSWorkspace",
    ):
        assert hasattr(appkit, name), name
