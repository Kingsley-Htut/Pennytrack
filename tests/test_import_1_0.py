"""Importing 1.0 data from inside the Mac app (FR-32, Step 16).

The preview reads a file as the migration would, without writing anything.
The pages pick the file with a stand-in for the Mac's open dialog, preview
it, back up the database and import it with the same migration service as
``pennytrack migrate-json``. All data is synthetic and every file is in
pytest's ``tmp_path``.
"""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from flask.testing import FlaskClient
from helpers import build_app, form_token, seed, stored, text
from werkzeug.test import TestResponse

from pennytrack.json_migration import MigrationError, preview_json
from pennytrack.repository import StorageError
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import import_1_0 as import_pages
from pennytrack.web.desktop import BACKUPS_FOLDER, DESKTOP_ACTIONS, JSON_DATA
from pennytrack.web.import_1_0 import (
    CHANGED_SINCE_PREVIEW,
    JSON_FILE_TYPES,
    NOT_EMPTY,
)

EXPENSES = [
    {
        "id": "EXP-0001",
        "date": "2026-10-03",
        "amount": "45.90",
        "category": "Food",
        "description": "Weekly groceries",
    },
    {
        "id": "EXP-0002",
        "date": "2026-10-05",
        "amount": "12.50",
        "category": "Transport",
        "description": "Tram top-up",
    },
    {
        "id": "EXP-0005",
        "date": "2026-09-28",
        "amount": "0.10",
        "category": "Other",
        "description": "Tiny <b>tag</b>",
    },
]


def write_json(path: Path, expenses: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps({"version": 1, "expenses": expenses}), encoding="utf-8")
    return path


@pytest.fixture
def json_file(tmp_path: Path) -> Path:
    return write_json(tmp_path / "expenses.json", EXPENSES)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    path = folder / "pennytrack.db"
    SqliteExpenseRepository(path).check()
    return path


# --- preview_json() ---


def test_the_preview_reads_what_the_file_holds(json_file: Path) -> None:
    found = preview_json(json_file)
    assert found.json_path == json_file
    assert found.expense_count == 3
    assert found.total == Decimal("58.50")
    assert (found.first_id, found.last_id) == ("EXP-0001", "EXP-0005")
    assert found.first_date.isoformat() == "2026-09-28"
    assert found.last_date.isoformat() == "2026-10-05"
    assert found.sha256 == hashlib.sha256(json_file.read_bytes()).hexdigest()


def test_the_preview_writes_nothing(json_file: Path) -> None:
    before = sorted(json_file.parent.iterdir())
    preview_json(json_file)
    assert sorted(json_file.parent.iterdir()) == before


def test_an_empty_file_previews_as_nothing(tmp_path: Path) -> None:
    found = preview_json(write_json(tmp_path / "expenses.json", []))
    assert found.expense_count == 0
    assert found.total == Decimal(0)
    assert found.first_id is None and found.first_date is None


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(MigrationError, match="no 1.0 data file"):
        preview_json(tmp_path / "missing.json")


def test_a_damaged_file_is_refused(tmp_path: Path) -> None:
    damaged = tmp_path / "expenses.json"
    damaged.write_text("{not json", encoding="utf-8")
    with pytest.raises(StorageError):
        preview_json(damaged)


def test_duplicate_ids_are_refused(tmp_path: Path) -> None:
    twice = write_json(tmp_path / "expenses.json", [EXPENSES[0], EXPENSES[0]])
    with pytest.raises(StorageError, match="duplicate ID"):
        preview_json(twice)


# --- The pages ---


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


def in_app(database: Path, mac: FakeMac, found: Path | None = None) -> FlaskClient:
    settings = {
        DESKTOP_ACTIONS: mac,
        BACKUPS_FOLDER: database.parent / "backups",
        JSON_DATA: found if found is not None else database.parent / "expenses.json",
    }
    return build_app(database, **settings).test_client()


def token(client: FlaskClient) -> str:
    return form_token(text(client.get("/import-export")))


def choose(client: FlaskClient) -> TestResponse:
    return client.post("/import-1.0/choose", data={"csrf_token": token(client)})


def preview_page(client: FlaskClient, json_file: Path, mac: FakeMac) -> str:
    mac.answer = json_file
    choose(client)
    return text(client.get("/import-1.0"))


def sha_in(page: str) -> str:
    marker = 'name="sha256" value="'
    start = page.index(marker) + len(marker)
    return page[start : page.index('"', start)]


def do_import(client: FlaskClient, sha256: str) -> TestResponse:
    return client.post(
        "/import-1.0/import", data={"csrf_token": token(client), "sha256": sha256}
    )


def test_choosing_asks_for_a_json_file_and_previews_it(
    database: Path, json_file: Path
) -> None:
    mac = FakeMac(json_file)
    client = in_app(database, mac)
    response = choose(client)
    assert mac.asked == [JSON_FILE_TYPES]
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/import-1.0")
    page = text(client.get("/import-1.0"))
    assert "Nothing has been imported yet." in page
    assert str(json_file) in page
    for shown in ("<dd>3</dd>", "$58.50", "2026-09-28 to 2026-10-05"):
        assert shown in page
    assert "EXP-0001 to EXP-0005" in page
    assert "Import 3 expenses" in page
    assert stored(database) == []


def test_cancelling_the_dialog_goes_back_and_chooses_nothing(
    database: Path,
) -> None:
    client = in_app(database, FakeMac(None))
    response = choose(client)
    assert response.headers["Location"].endswith("/import-export#import-1-0")
    assert client.get("/import-1.0").status_code == 303


def test_import_it_now_previews_the_found_file(database: Path, tmp_path: Path) -> None:
    found = write_json(database.parent / "expenses.json", EXPENSES[:1])
    client = in_app(database, FakeMac(), found)
    response = client.post("/import-1.0/found", data={"csrf_token": token(client)})
    assert response.headers["Location"].endswith("/import-1.0")
    assert "Import 1 expense<" in text(client.get("/import-1.0"))


def test_import_it_now_without_the_file_says_so(database: Path) -> None:
    client = in_app(database, FakeMac())
    response = client.post(
        "/import-1.0/found", data={"csrf_token": token(client)}, follow_redirects=True
    )
    assert "no PennyTrack 1.0 data in the data folder" in text(response)


def test_importing_copies_checks_and_backs_up(database: Path, json_file: Path) -> None:
    original = json_file.read_bytes()
    mac = FakeMac()
    client = in_app(database, mac)
    page = preview_page(client, json_file, mac)
    response = do_import(client, sha_in(page))
    assert response.status_code == 200
    done = text(response)
    assert "Imported 3 expenses from PennyTrack 1.0." in done
    assert done.count("Matches") == 3
    assert "Does not match" not in done
    assert [row[0] for row in stored(database)] == ["EXP-0001", "EXP-0002", "EXP-0005"]
    # The JSON file is unchanged; a copy sits beside it, and the database
    # was backed up first.
    assert json_file.read_bytes() == original
    assert json_file.with_name("expenses.json.pre-sqlite.bak").read_bytes() == original
    assert database.with_name("pennytrack.db.pre-import-0001.bak").is_file()
    assert str(database.with_name("pennytrack.db.pre-import-0001.bak")) in done
    # The choice is used up.
    assert client.get("/import-1.0").status_code == 303


def test_user_text_in_the_file_is_escaped_after_import(
    database: Path, json_file: Path
) -> None:
    mac = FakeMac()
    client = in_app(database, mac)
    do_import(client, sha_in(preview_page(client, json_file, mac)))
    assert "Tiny &lt;b&gt;tag&lt;/b&gt;" in text(client.get("/expenses"))


def test_a_file_changed_after_the_preview_is_previewed_again(
    database: Path, json_file: Path
) -> None:
    mac = FakeMac()
    client = in_app(database, mac)
    sha256 = sha_in(preview_page(client, json_file, mac))
    write_json(json_file, EXPENSES[:2])
    response = do_import(client, sha256)
    assert response.status_code == 409
    page = text(response)
    assert CHANGED_SINCE_PREVIEW in page
    assert "Import 2 expenses" in page
    assert stored(database) == []


def test_a_database_with_expenses_cannot_take_a_1_0_import(
    database: Path, json_file: Path
) -> None:
    seed(database, [("2026-12-01", "4.50", "Food", "Tea")])
    mac = FakeMac()
    client = in_app(database, mac)
    page = preview_page(client, json_file, mac)
    assert "already has expenses" in page
    assert 'name="sha256"' not in page
    sha256 = hashlib.sha256(json_file.read_bytes()).hexdigest()
    response = do_import(client, sha256)
    assert response.status_code == 409
    assert NOT_EMPTY in text(response)
    assert len(stored(database)) == 1
    assert not database.with_name("pennytrack.db.pre-import-0001.bak").exists()


def test_a_file_that_cannot_be_read_offers_another(
    database: Path, tmp_path: Path
) -> None:
    damaged = tmp_path / "expenses.json"
    damaged.write_text("{not json", encoding="utf-8")
    mac = FakeMac(damaged)
    client = in_app(database, mac)
    choose(client)
    response = client.get("/import-1.0")
    assert response.status_code == 400
    page = text(response)
    assert 'role="alert"' in page
    assert "Choose another file" in page


def test_an_empty_file_has_nothing_to_import(database: Path, tmp_path: Path) -> None:
    empty = write_json(tmp_path / "expenses.json", [])
    mac = FakeMac()
    page = preview_page(in_app(database, mac), empty, mac)
    assert "nothing to import" in page
    assert 'name="sha256"' not in page


def test_a_failed_import_removes_its_backup_and_changes_nothing(
    database: Path, json_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(json_path: Path, db_path: Path) -> None:
        raise MigrationError("Cannot write the database. Nothing was changed.")

    mac = FakeMac()
    client = in_app(database, mac)
    sha256 = sha_in(preview_page(client, json_file, mac))
    monkeypatch.setattr(import_pages, "migrate_json_to_sqlite", broken)
    response = do_import(client, sha256)
    assert response.status_code == 500
    assert "Nothing was changed." in text(response)
    assert stored(database) == []
    assert not database.with_name("pennytrack.db.pre-import-0001.bak").exists()


def test_the_pages_need_their_form_tokens(database: Path, json_file: Path) -> None:
    mac = FakeMac(json_file)
    client = in_app(database, mac)
    assert client.post("/import-1.0/choose").status_code == 400
    assert client.post("/import-1.0/found").status_code == 400
    assert mac.asked == []


# --- Where the import is offered ---


def test_import_export_offers_the_1_0_import_in_the_app(database: Path) -> None:
    page = text(in_app(database, FakeMac()).get("/import-export"))
    assert 'id="import-1-0"' in page
    assert "Choose expenses.json" in page
    assert "Preview the data found" not in page


def test_import_export_offers_the_found_file(database: Path) -> None:
    found = write_json(database.parent / "expenses.json", EXPENSES)
    page = text(in_app(database, FakeMac(), found).get("/import-export"))
    assert str(found) in page
    assert "Preview the data found" in page


def test_import_export_explains_when_there_are_expenses(database: Path) -> None:
    seed(database, [("2026-12-01", "4.50", "Food", "Tea")])
    page = text(in_app(database, FakeMac()).get("/import-export"))
    assert "already has expenses" in page
    assert "Choose expenses.json" not in page


def test_welcome_offers_to_import_the_found_file(database: Path) -> None:
    found = write_json(database.parent / "expenses.json", EXPENSES)
    page = text(in_app(database, FakeMac(), found).get("/welcome"))
    assert "Data from PennyTrack 1.0 was found" in page
    assert "Import it now" in page
    assert str(found) in page


@pytest.mark.parametrize(
    ("method", "address"),
    [
        ("post", "/import-1.0/choose"),
        ("post", "/import-1.0/found"),
        ("get", "/import-1.0"),
        ("post", "/import-1.0/import"),
    ],
)
def test_browser_mode_has_no_1_0_import(
    database: Path, method: str, address: str
) -> None:
    client = build_app(database).test_client()
    data = {"csrf_token": form_token(text(client.get("/settings")))}
    response = getattr(client, method)(address, data=data)
    assert response.status_code == 404


def test_browser_mode_import_export_is_as_in_2_0(database: Path) -> None:
    page = text(build_app(database).test_client().get("/import-export"))
    assert "PennyTrack 1.0" not in page
