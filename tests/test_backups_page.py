"""The Backups page: back up now, the list, restore (FR-34, FR-35, Step 17).

The web app is given a stand-in for the Mac app's actions and a backups
folder, as the app's shell gives them; the real BackupService (Step 11) does
the work. Browser mode has no Backups page. All data is synthetic and every
file is in pytest's ``tmp_path``.
"""

import datetime
import os
import shutil
from pathlib import Path
from urllib.parse import quote

import pytest
from flask.testing import FlaskClient
from helpers import build_app, form_token, seed, stored, text
from markupsafe import escape
from werkzeug.test import TestResponse

from pennytrack.backup_service import BackupKind, BackupService
from pennytrack.import_backup import backup_before_import
from pennytrack.web.backups_pages import BACKUP_FILE_TYPES, CHANGED_SINCE_CHECK
from pennytrack.web.desktop import BACKUP_PROBLEM, BACKUPS_FOLDER, DESKTOP_ACTIONS
from pennytrack.web.formatting import size_label, time_label

MELBOURNE = datetime.timezone(datetime.timedelta(hours=11))


class FakeMac:
    """Stands in for the Mac app's actions: answers the open dialog."""

    def __init__(self, answer: Path | None = None) -> None:
        self.answer = answer
        self.asked: list[tuple[str, ...]] = []

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return None

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        self.asked.append(file_types)
        return self.answer

    def show_in_finder(self, path: Path) -> None:
        pass


@pytest.fixture
def database(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    path = folder / "pennytrack.db"
    seed(path, [("2026-12-01", "4.50", "Food", "Tea")])
    return path


@pytest.fixture
def mac() -> FakeMac:
    return FakeMac()


def backups_folder(database: Path) -> Path:
    return database.parent / "backups"


def in_app(database: Path, mac: FakeMac, **extra: object) -> FlaskClient:
    settings = {
        DESKTOP_ACTIONS: mac,
        BACKUPS_FOLDER: backups_folder(database),
        **extra,
    }
    return build_app(database, **settings).test_client()


def service(database: Path) -> BackupService:
    return BackupService(database, backups_folder(database))


def token(client: FlaskClient) -> str:
    return form_token(text(client.get("/backups")))


def post(client: FlaskClient, address: str, **form: str) -> TestResponse:
    return client.post(address, data={"csrf_token": token(client), **form})


def confirm_address(name: str) -> str:
    """The address of the confirmation page for the backup named ``name``."""
    return f"/backups/restore?backup={quote(name)}"


def sha_in(page: str) -> str:
    marker = 'name="sha256" value="'
    start = page.index(marker) + len(marker)
    return page[start : page.index('"', start)]


# --- The page ---


def test_the_page_explains_the_rules_and_starts_empty(
    database: Path, mac: FakeMac
) -> None:
    page = text(in_app(database, mac).get("/backups"))
    assert "<h1>Backups</h1>" in page
    assert "the newest 10 are kept" in page
    assert "never deleted" in page
    assert str(backups_folder(database)) in page
    assert "There are no backups yet." in page


def test_back_up_now_makes_a_manual_backup(database: Path, mac: FakeMac) -> None:
    client = in_app(database, mac)
    response = post(client, "/backups/now")
    assert response.status_code == 303
    (made,) = service(database).list_backups(BackupKind.MANUAL)
    page = text(client.get("/backups"))
    assert f"Backed up your data to {made.path.name}." in page
    assert "<td>Manual</td>" in page
    assert time_label(made.made) in page
    assert size_label(made.size) in page


def test_the_list_shows_every_kind_newest_first(database: Path, mac: FakeMac) -> None:
    older = backup_before_import(database)
    assert older is not None
    # An hour ago, so the order does not depend on how fast the test runs.
    an_hour_ago = older.stat().st_mtime - 3600
    os.utime(older, (an_hour_ago, an_hour_ago))
    service(database).back_up(BackupKind.AUTOMATIC)
    page = text(in_app(database, mac).get("/backups"))
    assert page.index("<td>Automatic</td>") < page.index("<td>Import</td>")
    assert page.count("Restore<span") == 2


def test_each_restore_link_names_its_backup_for_screen_readers(
    database: Path, mac: FakeMac
) -> None:
    made = service(database).back_up(BackupKind.MANUAL)
    page = text(in_app(database, mac).get("/backups"))
    assert f"?backup={quote(made.path.name)}" in page
    hidden = f"the manual backup from {time_label(made.made)}"
    assert hidden in page


# --- Restore ---


def test_restore_asks_first_and_compares_the_backup_with_now(
    database: Path, mac: FakeMac
) -> None:
    made = service(database).back_up(BackupKind.MANUAL)
    seed(database, [("2026-12-02", "10.00", "Food", "Lunch")])
    page = text(in_app(database, mac).get(confirm_address(made.path.name)))
    assert "<h1>Restore this backup?</h1>" in page
    assert (
        "Your current data will be replaced. A safety backup of it is made first."
        in page
    )
    assert "<td>1 expense</td>" in page and "<td>2 expenses</td>" in page
    assert "<td>$4.50</td>" in page and "<td>$14.50</td>" in page
    assert 'class="button button-danger"' in page
    assert len(stored(database)) == 2


def test_restoring_replaces_the_data_after_a_safety_backup(
    database: Path, mac: FakeMac
) -> None:
    made = service(database).back_up(BackupKind.MANUAL)
    seed(database, [("2026-12-02", "10.00", "Food", "Lunch")])
    client = in_app(database, mac)
    page = text(client.get(confirm_address(made.path.name)))
    response = post(
        client, "/backups/restore", backup=made.path.name, sha256=sha_in(page)
    )
    assert response.status_code == 303
    assert [row[4] for row in stored(database)] == ["Tea"]
    (safety,) = service(database).list_backups(BackupKind.SAFETY)
    after = text(client.get("/backups"))
    assert "You now have 1 expense, $4.50 in all." in after
    assert safety.path.name in after
    assert "restore it to undo this" in after


def test_a_backup_that_changed_is_checked_again(database: Path, mac: FakeMac) -> None:
    made = service(database).back_up(BackupKind.MANUAL)
    seed(database, [("2026-12-02", "10.00", "Food", "Lunch")])
    client = in_app(database, mac)
    response = post(client, "/backups/restore", backup=made.path.name, sha256="0" * 64)
    assert response.status_code == 409
    page = text(response)
    assert CHANGED_SINCE_CHECK in page
    assert 'name="sha256"' in page
    assert len(stored(database)) == 2


def test_a_damaged_backup_is_refused_and_changes_nothing(
    database: Path, mac: FakeMac
) -> None:
    folder = backups_folder(database)
    folder.mkdir()
    damaged = folder / "pennytrack-manual-20261220-093000+1100.db"
    damaged.write_bytes(b"not a database " * 40)
    response = in_app(database, mac).get(confirm_address(damaged.name))
    assert response.status_code == 400
    page = text(response)
    assert 'role="alert"' in page
    assert "Nothing was changed." in page
    assert len(stored(database)) == 1


@pytest.mark.parametrize(
    "name", ["", "pennytrack.db", "../pennytrack.db", "/etc/hosts", "missing.db"]
)
def test_only_listed_backups_can_be_restored(
    database: Path, mac: FakeMac, name: str
) -> None:
    service(database).back_up(BackupKind.MANUAL)
    client = in_app(database, mac)
    assert client.get(confirm_address(name)).status_code == 404
    response = post(client, "/backups/restore", backup=name, sha256="0" * 64)
    assert response.status_code == 404
    assert len(stored(database)) == 1


def test_restore_from_a_chosen_file(
    database: Path, mac: FakeMac, tmp_path: Path
) -> None:
    made = service(database).back_up(BackupKind.MANUAL)
    elsewhere = tmp_path / "external" / "copy.db"
    elsewhere.parent.mkdir()
    shutil.copyfile(made.path, elsewhere)
    seed(database, [("2026-12-02", "10.00", "Food", "Lunch")])
    mac.answer = elsewhere
    client = in_app(database, mac)
    response = post(client, "/backups/choose")
    assert mac.asked == [BACKUP_FILE_TYPES]
    assert response.headers["Location"].endswith("/backups/restore?backup=file")
    page = text(client.get("/backups/restore?backup=file"))
    assert "Chosen file" in page and str(elsewhere) in page
    post(client, "/backups/restore", backup="file", sha256=sha_in(page))
    assert [row[4] for row in stored(database)] == ["Tea"]
    # The chosen file is used up.
    assert client.get("/backups/restore?backup=file").status_code == 404


def test_cancelling_the_open_dialog_goes_back(database: Path, mac: FakeMac) -> None:
    response = post(in_app(database, mac), "/backups/choose")
    assert response.headers["Location"].endswith("/backups")


def test_the_forms_need_their_tokens(database: Path, mac: FakeMac) -> None:
    client = in_app(database, mac)
    for address in ("/backups/now", "/backups/choose", "/backups/restore"):
        assert client.post(address).status_code == 400
    assert service(database).list_backups(BackupKind.MANUAL) == []
    assert mac.asked == []


# --- A failed automatic backup at launch ---


def test_the_dashboard_warns_when_the_automatic_backup_failed(
    database: Path, mac: FakeMac
) -> None:
    problem = "Today's automatic backup was not made. The disk is full."
    client = in_app(database, mac, **{BACKUP_PROBLEM: problem})
    page = text(client.get("/"))
    assert 'class="banner banner-warning" role="status"' in page
    assert str(escape(problem)) in page
    assert '<a href="/backups">Go to Backups</a>' in page


def test_back_up_now_clears_the_warning(database: Path, mac: FakeMac) -> None:
    client = in_app(database, mac, **{BACKUP_PROBLEM: "The backup failed."})
    post(client, "/backups/now")
    assert "banner-warning" not in text(client.get("/"))


# --- Browser mode ---


def test_the_navigation_lists_backups_only_in_the_app(
    database: Path, mac: FakeMac
) -> None:
    assert '<a href="/backups"' in text(in_app(database, mac).get("/expenses"))
    browser = build_app(database).test_client()
    assert '<a href="/backups"' not in text(browser.get("/expenses"))


@pytest.mark.parametrize(
    ("method", "address"),
    [
        ("get", "/backups"),
        ("post", "/backups/now"),
        ("post", "/backups/choose"),
        ("get", "/backups/restore?backup=file"),
        ("post", "/backups/restore"),
    ],
)
def test_browser_mode_has_no_backups_page(
    database: Path, method: str, address: str
) -> None:
    client = build_app(database).test_client()
    data = {"csrf_token": form_token(text(client.get("/settings")))}
    assert getattr(client, method)(address, data=data).status_code == 404


# --- How times and sizes are written ---


@pytest.mark.parametrize(
    ("moment", "label"),
    [
        (
            datetime.datetime(2026, 12, 20, 14, 5, tzinfo=MELBOURNE),
            "20 Dec 2026, 14:05",
        ),
        (datetime.datetime(2027, 1, 3, 9, 0, tzinfo=MELBOURNE), "3 Jan 2027, 09:00"),
    ],
)
def test_time_label(moment: datetime.datetime, label: str) -> None:
    assert time_label(moment) == label


@pytest.mark.parametrize(
    ("size", "label"),
    [
        (0, "0 bytes"),
        (1, "1 byte"),
        (1023, "1023 bytes"),
        (1024, "1 KB"),
        (86_000, "84 KB"),
        (1_258_291, "1.2 MB"),
    ],
)
def test_size_label(size: int, label: str) -> None:
    assert size_label(size) == label
