"""The hardening pass for the Mac app (Step 21, issue #84).

Each test puts the app's pages in a situation that can happen on a real Mac
and checks that PennyTrack reports it clearly, changes nothing it should not,
and leaves nothing half written: the data folder removed while the app
runs, a full disk during a backup, another program holding the database
during a backup or a restore, and web pages trying to read the app's
answers. The
web app is set up as the Mac app's shell sets it up (a stand-in for the Mac,
a backups folder, no database created on use). All data is synthetic and
every file is in pytest's ``tmp_path``.
"""

import shutil
import sqlite3
import threading
from pathlib import Path
from urllib.parse import quote

import pytest
from flask.testing import FlaskClient
from helpers import build_app, form_token, seed, stored, text

from pennytrack import backup_service
from pennytrack.backup_service import BackupKind, BackupService
from pennytrack.repository import StorageError
from pennytrack.web.desktop import BACKUPS_FOLDER, DESKTOP_ACTIONS


class FakeMac:
    """Stands in for the Mac app's actions; these tests never use them."""

    def choose_save_path(self, suggested_name: str) -> Path | None:
        return None

    def choose_open_path(self, file_types: tuple[str, ...]) -> Path | None:
        return None

    def show_in_finder(self, path: Path) -> None:
        return None


@pytest.fixture
def database(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    path = folder / "pennytrack.db"
    seed(path, [("2026-12-01", "4.50", "Food", "Tea")])
    return path


def backups(database: Path) -> Path:
    return database.parent / "backups"


def in_app(database: Path) -> FlaskClient:
    """A client for the web app as the Mac app's shell builds it."""
    settings = {
        DESKTOP_ACTIONS: FakeMac(),
        BACKUPS_FOLDER: backups(database),
        "CREATE_MISSING_DATABASE": False,
    }
    return build_app(database, **settings).test_client()


def files_in(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# --- The data folder removed while the app runs ------------------------------


def test_pages_say_the_database_is_missing_and_never_make_a_new_one(
    database: Path,
) -> None:
    client = in_app(database)
    assert client.get("/expenses").status_code == 200
    shutil.rmtree(database.parent)

    response = client.get("/expenses")

    assert response.status_code == 503
    assert "is missing" in text(response)
    assert not database.parent.exists()


def test_back_up_now_without_the_data_folder_explains_and_makes_nothing(
    database: Path,
) -> None:
    client = in_app(database)
    token = form_token(text(client.get("/backups")))
    shutil.rmtree(database.parent)

    response = client.post("/backups/now", data={"csrf_token": token})

    assert response.status_code in (500, 503)
    assert "There is no database at" in text(response) or "is missing" in text(response)
    assert not database.parent.exists()


# --- A full disk during a backup ---------------------------------------------


def test_a_full_disk_during_back_up_now_leaves_nothing_behind(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def disk_full(source: Path, destination: Path, **options: object) -> None:
        destination.write_bytes(b"half a backup")
        raise StorageError(f"Cannot back up {source}: database or disk is full")

    monkeypatch.setattr(backup_service, "copy_database", disk_full)
    client = in_app(database)
    token = form_token(text(client.get("/backups")))

    response = client.post("/backups/now", data={"csrf_token": token})

    page = text(response)
    assert response.status_code == 500
    assert "could not back up" in page
    assert "database or disk is full" in page
    assert files_in(backups(database)) == []
    assert [row[4] for row in stored(database)] == ["Tea"]


# --- Another program holding the database -----------------------------------


def held_by_another_program(database: Path) -> sqlite3.Connection:
    """Hold an exclusive lock on the database, as a database browser can."""
    other = sqlite3.connect(database, check_same_thread=False)
    other.execute("BEGIN EXCLUSIVE")
    return other


def test_back_up_now_while_another_program_holds_the_database(
    database: Path,
) -> None:
    client = in_app(database)
    token = form_token(text(client.get("/backups")))
    other = held_by_another_program(database)
    answer: dict[str, object] = {}

    def back_up_now() -> None:
        response = client.post("/backups/now", data={"csrf_token": token})
        answer["status"] = response.status_code
        answer["page"] = text(response)

    request = threading.Thread(target=back_up_now, daemon=True)
    try:
        request.start()
        # Python would retry the copy for ever; the app gives up after the
        # connection's 5 second timeout.
        request.join(20)
    finally:
        other.rollback()
        other.close()

    assert not request.is_alive(), "Back up now waited for ever"
    assert answer["status"] == 500
    assert "is busy: another program is using it" in str(answer["page"])
    assert files_in(backups(database)) == []


def test_a_restore_while_another_program_holds_the_database_changes_nothing(
    database: Path,
) -> None:
    made = BackupService(database, backups(database)).back_up(BackupKind.MANUAL)
    seed(database, [("2026-12-02", "10.00", "Food", "Lunch")])
    before = database.stat().st_ino
    client = in_app(database)
    page = text(client.get(f"/backups/restore?backup={quote(made.path.name)}"))
    marker = 'name="sha256" value="'
    sha = page[page.index(marker) + len(marker) :].split('"', 1)[0]
    form = {"csrf_token": form_token(page), "backup": made.path.name, "sha256": sha}

    other = held_by_another_program(database)
    try:
        response = client.post("/backups/restore", data=form)
    finally:
        other.rollback()
        other.close()

    page = text(response)
    assert response.status_code == 400
    assert "The restore was not started." in page
    assert "is busy: another program is using it" in page
    assert "Nothing was changed." in page
    # The same file, never replaced, with both expenses; no safety backup.
    assert database.stat().st_ino == before
    assert [row[4] for row in stored(database)] == ["Tea", "Lunch"]
    assert files_in(backups(database)) == [made.path.name]


# --- Web pages reading the app's answers -------------------------------------


@pytest.mark.parametrize("path", ["/api/expenses", "/api/health", "/"])
def test_no_answer_invites_another_website_to_read_it(
    database: Path, path: str
) -> None:
    response = in_app(database).get(path, headers={"Origin": "https://example.com"})
    assert "Access-Control-Allow-Origin" not in response.headers
    assert "Access-Control-Allow-Credentials" not in response.headers


def test_a_preflight_from_another_website_is_not_allowed(database: Path) -> None:
    response = in_app(database).options(
        "/api/expenses",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "Access-Control-Allow-Origin" not in response.headers
    assert "Access-Control-Allow-Methods" not in response.headers
