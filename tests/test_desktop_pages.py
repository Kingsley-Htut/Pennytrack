"""The pages that come with the Mac app: Welcome, Your data, Settings (FR-31, FR-37).

The web app is given a stand-in for the Mac app's actions (DESKTOP_ACTIONS),
its log file and its backups folder, as the app's shell gives them. Browser
mode, with none of them, keeps the 2.0 pages; the last tests check that.
"""

from pathlib import Path

import pytest
from flask.testing import FlaskClient
from helpers import build_app, form_token, seed, text
from werkzeug.test import TestResponse

from pennytrack.settings_service import SettingsService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.desktop import BACKUPS_FOLDER, DESKTOP_ACTIONS, LOG_FILE
from pennytrack.web.desktop_pages import ISSUES_URL


class FakeMac:
    """Stands in for the Mac app's actions: records "Show in Finder"."""

    def __init__(self) -> None:
        self.shown: list[Path] = []

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return None

    def show_in_finder(self, path: Path) -> None:
        self.shown.append(path)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    data.mkdir()
    return data


@pytest.fixture
def database(folder: Path) -> Path:
    path = folder / "pennytrack.db"
    SqliteExpenseRepository(path).check()
    return path


@pytest.fixture
def log_file(tmp_path: Path) -> Path:
    path = tmp_path / "logs" / "pennytrack.log"
    path.parent.mkdir()
    path.write_text("", encoding="utf-8")
    return path


@pytest.fixture
def mac() -> FakeMac:
    return FakeMac()


def in_app(database: Path, mac: FakeMac, log_file: Path | None = None) -> FlaskClient:
    """A test client for the web app as the Mac app runs it."""
    settings = {
        DESKTOP_ACTIONS: mac,
        LOG_FILE: log_file,
        BACKUPS_FOLDER: database.parent / "backups",
    }
    return build_app(database, **settings).test_client()


def in_browser(database: Path) -> FlaskClient:
    return build_app(database).test_client()


# --- The welcome page ---


def test_a_new_user_sees_the_welcome_page_first(database: Path, mac: FakeMac) -> None:
    response = in_app(database, mac).get("/")
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/welcome")


def test_the_welcome_page_says_where_the_data_is(database: Path, mac: FakeMac) -> None:
    page = text(in_app(database, mac).get("/welcome"))
    assert "<h1>Welcome to PennyTrack</h1>" in page
    assert str(database) in page
    assert "There is no account, and nothing is sent anywhere." in page
    assert "keeps the newest 10 automatic backups" in page
    assert "Show the database in Finder" in page
    assert 'name="item" value="database"' in page
    assert 'name="back" value="welcome"' in page


def test_start_using_pennytrack_opens_the_dashboard_for_good(
    database: Path, mac: FakeMac
) -> None:
    client = in_app(database, mac)
    token = form_token(text(client.get("/welcome")))
    response = client.post("/welcome", data={"csrf_token": token})
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/")
    assert client.get("/").status_code == 200
    # Remembered in the database, so a new launch opens the dashboard too.
    assert in_app(database, mac).get("/").status_code == 200
    assert SettingsService(SqliteExpenseRepository(database)).welcome_finished()


def test_start_using_pennytrack_needs_the_form_token(
    database: Path, mac: FakeMac
) -> None:
    client = in_app(database, mac)
    assert client.post("/welcome").status_code == 400
    assert client.get("/").status_code == 303


def test_an_existing_expense_skips_the_welcome_page(
    database: Path, mac: FakeMac
) -> None:
    seed(database, [("2026-12-01", "4.50", "Food", "Tea")])
    assert in_app(database, mac).get("/").status_code == 200


def test_browser_mode_never_shows_the_welcome_page_first(database: Path) -> None:
    assert in_browser(database).get("/").status_code == 200


def test_the_welcome_page_in_a_browser_has_no_mac_parts(database: Path) -> None:
    page = text(in_browser(database).get("/welcome"))
    assert str(database) in page
    assert "in Finder" not in page
    assert "automatic backups" not in page


# --- Your data ---


def test_your_data_lists_every_file_with_show_in_finder(
    database: Path, mac: FakeMac, log_file: Path
) -> None:
    page = text(in_app(database, mac, log_file).get("/data"))
    assert "<h1>Your data</h1>" in page
    for path in (database.parent, database, log_file):
        assert f"<dd>{path}</dd>" in page
    for button in (
        "Show the data folder in Finder",
        "Show the database in Finder",
        "Show the log file in Finder",
    ):
        assert button in page


def test_your_data_without_a_log_file_leaves_it_out(
    database: Path, mac: FakeMac
) -> None:
    page = text(in_app(database, mac, None).get("/data"))
    assert "Log file" not in page
    assert "Show the database in Finder" in page


def test_your_data_in_a_browser_shows_paths_only(database: Path) -> None:
    page = text(in_browser(database).get("/data"))
    assert f"<dd>{database}</dd>" in page
    assert "in Finder" not in page


# --- Show in Finder ---


def show(client: FlaskClient, **form: str) -> TestResponse:
    token = form_token(text(client.get("/data")))
    return client.post("/data/show", data={"csrf_token": token, **form})


@pytest.mark.parametrize("key", ["folder", "database", "log"])
def test_show_in_finder_opens_the_named_file(
    database: Path, mac: FakeMac, log_file: Path, key: str
) -> None:
    expected = {"folder": database.parent, "database": database, "log": log_file}
    response = show(in_app(database, mac, log_file), item=key, back="data")
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/data")
    assert mac.shown == [expected[key]]


@pytest.mark.parametrize(
    ("back", "page"),
    [("welcome", "/welcome"), ("settings", "/settings"), ("elsewhere", "/data")],
)
def test_show_in_finder_returns_only_to_known_pages(
    database: Path, mac: FakeMac, back: str, page: str
) -> None:
    response = show(in_app(database, mac), item="database", back=back)
    assert response.headers["Location"].endswith(page)


@pytest.mark.parametrize("item", ["", "log", "/etc/hosts", "../pennytrack.db"])
def test_show_in_finder_refuses_anything_else(
    database: Path, mac: FakeMac, item: str
) -> None:
    # No log file was given, so "log" is unknown too.
    assert show(in_app(database, mac), item=item).status_code == 400
    assert mac.shown == []


def test_show_in_finder_needs_the_form_token(database: Path, mac: FakeMac) -> None:
    client = in_app(database, mac)
    assert client.post("/data/show", data={"item": "database"}).status_code == 400
    assert mac.shown == []


def test_show_in_finder_says_when_a_file_does_not_exist_yet(
    database: Path, mac: FakeMac, tmp_path: Path
) -> None:
    missing_log = tmp_path / "never-written.log"
    client = in_app(database, mac, missing_log)
    assert str(missing_log) in text(client.get("/data"))
    response = show(client, item="log", back="data")
    assert response.status_code == 303
    assert mac.shown == []
    assert "does not exist yet" in text(client.get("/data"))


def test_show_in_finder_is_not_in_browser_mode(database: Path) -> None:
    client = in_browser(database)
    token = form_token(text(client.get("/settings")))
    response = client.post("/data/show", data={"csrf_token": token, "item": "database"})
    assert response.status_code == 404


# --- Settings in the app (FR-37) ---


def test_settings_in_the_app_show_the_files_backups_version_and_help(
    database: Path, mac: FakeMac, log_file: Path
) -> None:
    page = text(in_app(database, mac, log_file).get("/settings"))
    assert f"<dd>{log_file}</dd>" in page
    assert f"<dd>{database.parent / 'backups'}</dd>" in page
    assert "keeps the newest 10 automatic backups" in page
    assert "Backups you make yourself are never deleted." in page
    assert '<h2 id="about-heading">About PennyTrack</h2>' in page
    assert 'id="report-a-problem"' in page
    assert "never amounts, descriptions or categories" in page
    assert "which include your Mac account name" in page
    assert "safe to attach" not in page
    assert f'href="{ISSUES_URL}" target="_blank" rel="noopener noreferrer"' in page
    assert 'href="/data"' in page
    assert "stop PennyTrack and copy the file" not in page


def test_settings_in_the_app_without_a_log_file_say_so(
    database: Path, mac: FakeMac
) -> None:
    page = text(in_app(database, mac, None).get("/settings"))
    assert "could not write its log file" in page


def test_settings_in_a_browser_are_as_in_2_0(database: Path) -> None:
    page = text(in_browser(database).get("/settings"))
    assert "stop PennyTrack and copy the file" in page
    assert "Report a problem" not in page
    assert "Backups folder" not in page
