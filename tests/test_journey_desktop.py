"""Journeys through the Mac app: the real shell, server and pages (Step 21).

Each test runs ``run_app`` with a fake window (ADR 0027) and, while the
"window" is open, uses the app over real HTTP the way the window does: the
start address with its launch secret, the cookies, the forms with their CSRF
tokens. Everything else is real: the data folder, the lock, the database,
the backups and the local server on a free port. Every folder is in
pytest's ``tmp_path``, and HOME points there too, so nothing can reach
~/.pennytrack or ~/Library/Logs.

What these add to tests/test_desktop_shell.py, which checks each part of
startup and shutdown on its own: whole journeys that cross several pages
and the shell, from launch to quit.
"""

import datetime
import http.cookiejar
import json
import re
import shutil
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from pennytrack.backup_service import BackupKind, BackupService
from pennytrack.desktop.shell import ALREADY_RUNNING, run_app
from pennytrack.lock import AlreadyRunningError, acquire_lock
from pennytrack.web.server import HOST

ROOT = Path(__file__).resolve().parents[1]
MELBOURNE = datetime.timezone(datetime.timedelta(hours=11))
NOW = datetime.datetime(2026, 12, 21, 9, 30, tzinfo=MELBOURNE)

_FORM_TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')
_SHA256 = re.compile(r'name="sha256" value="([0-9a-f]{64})"')


def fixed_clock() -> datetime.datetime:
    """The same Monday morning in Melbourne for every test."""
    return NOW


class FakeMac:
    """The Mac things the pages ask for: dialogs answer what a test sets."""

    def __init__(self) -> None:
        self.open_answer: Path | None = None
        self.save_answer: Path | None = None
        self.shown: list[Path] = []

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return self.save_answer

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        return self.open_answer

    def show_in_finder(self, path: Path) -> None:
        self.shown.append(path)


class FakeWindow:
    """Stands in for the real window; ``during`` runs while it is "open"."""

    def __init__(self, during: Callable[["Window"], None] | None = None) -> None:
        self.mac = FakeMac()
        self.opened: list[str] = []
        self.errors: list[tuple[str, str, Path | None]] = []
        self.warnings: list[tuple[str, str]] = []
        self._during = during

    def show_app(self, start_url: str, log_file: Path | None) -> None:
        self.opened.append(start_url)
        if self._during is not None:
            self._during(Window(start_url))

    def show_error(self, title: str, message: str, log_file: Path | None) -> None:
        self.errors.append((title, message, log_file))

    def show_warning(self, title: str, message: str) -> None:
        self.warnings.append((title, message))

    def desktop_actions(self) -> FakeMac:
        return self.mac


class Window:
    """What the window's web view does: keep cookies, follow links, send forms."""

    def __init__(self, start_url: str) -> None:
        self.start_url = start_url
        port = urlsplit(start_url).port
        assert port is not None
        self.port = port
        self.home = f"http://{HOST}:{port}"
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        self.path = ""
        self.status = 0
        self.page = ""
        self._open(urllib.request.Request(start_url))

    def _open(self, request: urllib.request.Request) -> None:
        """Send a request and keep the final address, status and page.

        An error status is kept like any other, as the window shows the
        error page instead of failing.
        """
        try:
            reply = self._opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            reply = error
        with reply:
            self.path = urlsplit(reply.geturl()).path
            self.status = reply.status
            self.page = reply.read().decode("utf-8")

    def get(self, path: str) -> str:
        """Open one of the app's pages and return it."""
        self._open(urllib.request.Request(self.home + path))
        return self.page

    def post(self, path: str, fields: dict[str, str] | None = None) -> str:
        """Send a form from the current page, with that page's CSRF token."""
        match = _FORM_TOKEN.search(self.page)
        assert match is not None, f"{self.path} has no form token"
        body = {"csrf_token": match.group(1), **(fields or {})}
        request = urllib.request.Request(
            self.home + path,
            data=urllib.parse.urlencode(body).encode("ascii"),
            method="POST",
        )
        self._open(request)
        return self.page

    def sha256_on_page(self) -> str:
        """Return the SHA-256 a confirmation page sends back."""
        match = _SHA256.search(self.page)
        assert match is not None, f"{self.path} has no sha256 field"
        return match.group(1)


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


def run(window: FakeWindow, data: Path, logs: Path) -> int:
    """Run the app with the test folders and the fixed clock."""
    return run_app(window, data_folder=data, log_folder=logs, clock=fixed_clock)


def add(window: Window, day: str, amount: str, description: str) -> None:
    """Add an expense with the Add expense form."""
    window.get("/expenses/new")
    window.post(
        "/expenses/new",
        {
            "date": day,
            "amount": amount,
            "category": "Food",
            "description": description,
        },
    )
    assert "added." in window.page


def descriptions(window: Window) -> list[str]:
    """Return the descriptions on the Expenses page, in its order."""
    page = window.get("/expenses")
    return sorted(
        name for name in ("Tea", "Lunch", "Groceries", "Dinner") if name in page
    )


def backup_names(data: Path) -> list[str]:
    """Return the backup files' names, sorted."""
    folder = data / "backups"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def accepts_connections(port: int) -> bool:
    """True if something is listening on 127.0.0.1 at ``port``."""
    try:
        with socket.create_connection((HOST, port), timeout=1):
            return True
    except OSError:
        return False


def lock_is_free(database: Path) -> bool:
    """True if the database's lock can be taken now."""
    try:
        lock = acquire_lock(database, "the tests")
    except AlreadyRunningError:
        return False
    with lock:
        return True


# --- Backing up and restoring ------------------------------------------------


def test_back_up_change_restore_and_undo_the_restore(data: Path, logs: Path) -> None:
    seen: dict[str, object] = {}

    def use_the_app(window: Window) -> None:
        add(window, "2026-12-20", "4.50", "Tea")
        window.get("/backups")
        window.post("/backups/now")
        assert "Backed up your data to" in window.page
        (manual,) = [n for n in backup_names(data) if "-manual-" in n]

        add(window, "2026-12-21", "18.00", "Lunch")
        assert descriptions(window) == ["Lunch", "Tea"]

        window.get("/backups/restore?backup=" + urllib.parse.quote(manual))
        assert "1 expense" in window.page
        window.post(
            "/backups/restore", {"backup": manual, "sha256": window.sha256_on_page()}
        )
        assert "Restored the backup. You now have 1 expense" in window.page
        assert descriptions(window) == ["Tea"]
        (safety,) = [n for n in backup_names(data) if "-safety-" in n]
        seen["safety"] = safety

        # The safety backup undoes the restore.
        window.get("/backups/restore?backup=" + urllib.parse.quote(safety))
        window.post(
            "/backups/restore", {"backup": safety, "sha256": window.sha256_on_page()}
        )
        assert "You now have 2 expenses" in window.page
        assert descriptions(window) == ["Lunch", "Tea"]

    window = FakeWindow(use_the_app)
    assert run(window, data, logs) == 0
    assert window.errors == []
    assert "safety" in seen
    # The data survives the quit, and the next launch opens on it.
    later = FakeWindow(lambda w: seen.update(after=descriptions(w)))
    assert run(later, data, logs) == 0
    assert seen["after"] == ["Lunch", "Tea"]
    kinds = [
        backup.kind
        for backup in BackupService(
            data / "pennytrack.db", data / "backups"
        ).list_backups()
    ]
    assert kinds.count(BackupKind.MANUAL) == 1
    assert kinds.count(BackupKind.SAFETY) == 2


def test_a_damaged_backup_file_is_refused_and_nothing_changes(
    data: Path, logs: Path, tmp_path: Path
) -> None:
    damaged = tmp_path / "damaged.db"
    damaged.write_bytes(b"this is not a database" * 100)
    seen: dict[str, object] = {}

    def use_the_app(window: Window) -> None:
        add(window, "2026-12-20", "4.50", "Tea")
        window.get("/backups")
        fake.mac.open_answer = damaged
        window.post("/backups/choose")
        seen["status"] = window.status
        seen["page"] = window.page
        seen["after"] = descriptions(window)

    fake = FakeWindow(use_the_app)
    assert run(fake, data, logs) == 0
    assert seen["status"] == 400
    assert "Nothing was changed." in str(seen["page"])
    assert seen["after"] == ["Tea"]
    assert not [name for name in backup_names(data) if "-safety-" in name]


# --- Moving from 1.0 ---------------------------------------------------------


def test_1_0_data_found_at_launch_is_imported_from_the_welcome_page(
    data: Path, logs: Path
) -> None:
    data.mkdir()
    shutil.copy(ROOT / "examples/sample_expenses.json", data / "expenses.json")
    original = (data / "expenses.json").read_bytes()
    count = len(json.loads(original)["expenses"])
    seen: dict[str, object] = {}

    def use_the_app(window: Window) -> None:
        assert window.path == "/welcome"
        assert "Import it now" in window.page
        window.post("/import-1.0/found")
        assert window.path == "/import-1.0"
        window.post("/import-1.0/import", {"sha256": window.sha256_on_page()})
        seen["done"] = window.page
        window.get("/")
        seen["dashboard_path"] = window.path

    window = FakeWindow(use_the_app)
    assert run(window, data, logs) == 0
    assert window.errors == []
    done = str(seen["done"])
    assert f"Imported {count} expenses from PennyTrack 1.0." in done
    assert "Does not match" not in done
    # With expenses, the app now opens on the dashboard, not the welcome page.
    assert seen["dashboard_path"] == "/"
    assert (data / "expenses.json").read_bytes() == original
    reopened: list[str] = []
    assert run(FakeWindow(lambda w: reopened.append(w.path)), data, logs) == 0
    assert reopened == ["/"]


# --- One copy at a time, and a clean quit ------------------------------------


def test_a_second_launch_while_in_use_changes_nothing(
    data: Path, logs: Path, tmp_path: Path
) -> None:
    second = FakeWindow()
    seen: dict[str, object] = {}

    def use_the_app(window: Window) -> None:
        add(window, "2026-12-20", "4.50", "Tea")
        seen["second"] = run(second, data, tmp_path / "second-logs")
        # The first copy carries on as if nothing happened.
        add(window, "2026-12-21", "18.00", "Lunch")
        seen["after"] = descriptions(window)

    assert run(FakeWindow(use_the_app), data, logs) == 0
    assert seen["second"] == 1
    assert second.opened == []
    assert [title for title, _, _ in second.errors] == [ALREADY_RUNNING]
    assert seen["after"] == ["Lunch", "Tea"]


def test_quitting_after_pages_failed_still_stops_everything(
    data: Path, logs: Path
) -> None:
    seen: dict[str, object] = {}

    def use_the_app(window: Window) -> None:
        seen["port"] = window.port
        statuses = []
        for path in ("/no-such-page", "/backups/restore?backup=missing.db"):
            window.get(path)
            statuses.append(window.status)
        window.get("/expenses/new")
        window.post(
            "/expenses/new",
            {"date": "not a date", "amount": "-1", "category": "", "description": ""},
        )
        statuses.append(window.status)
        seen["statuses"] = statuses

    window = FakeWindow(use_the_app)
    assert run(window, data, logs) == 0
    assert seen["statuses"] == [404, 404, 400]
    assert window.errors == []
    assert not accepts_connections(int(seen["port"]))
    assert lock_is_free(data / "pennytrack.db")
