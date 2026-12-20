"""CSV export inside the Mac app: the save dialog instead of a download (FR-33).

The app's window cannot download files (desktop/window.py), so when the web
app is given the Mac app's actions (``DESKTOP_ACTIONS``), Export asks where
to save the file and writes it there. These tests give it a stand-in for the
save dialog. Browser mode, with no actions, keeps the 2.0 download, which
tests/test_export_download.py covers.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from flask.testing import FlaskClient
from helpers import build_app, seed, text

from pennytrack.export import DEFAULT_EXPORT_NAME, csv_bytes
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web.desktop import DESKTOP_ACTIONS

EXPORT = "/import-export/export"

ROWS = [
    ("2026-11-03", "12.50", "Food", "Lunch"),
    ("2026-12-01", "40.00", "Transport", "Train pass"),
    ("2026-12-15", "7.25", "Food", "Coffee beans"),
]


class FakeSaveDialog:
    """Stands in for the Mac's save dialog: answers with ``answer``."""

    def __init__(self, answer: Path | None) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def choose_save_path(self, suggested_name: str) -> Path | None:
        self.asked.append(suggested_name)
        return self.answer


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "pennytrack.db"
    seed(path, ROWS)
    return path


def app_client(database: Path, dialog: FakeSaveDialog) -> FlaskClient:
    return build_app(database, **{DESKTOP_ACTIONS: dialog}).test_client()


def test_export_asks_where_to_save_with_the_usual_name(
    database: Path, tmp_path: Path
) -> None:
    dialog = FakeSaveDialog(tmp_path / "chosen.csv")
    app_client(database, dialog).get(EXPORT)
    assert dialog.asked == [DEFAULT_EXPORT_NAME]


def test_export_writes_the_same_file_as_the_download(
    database: Path, tmp_path: Path
) -> None:
    target = tmp_path / "chosen.csv"
    client = app_client(database, FakeSaveDialog(target))
    response = client.get(EXPORT)
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/import-export")
    expenses = SqliteExpenseRepository(database).list_all()
    assert target.read_bytes() == csv_bytes(expenses)


def test_export_says_where_the_file_went(database: Path, tmp_path: Path) -> None:
    target = tmp_path / "chosen.csv"
    client = app_client(database, FakeSaveDialog(target))
    page = text(client.get(EXPORT, follow_redirects=True))
    assert f"Exported 3 expenses to {target}." in page
    assert 'role="status"' in page


def test_one_expense_is_singular(database: Path, tmp_path: Path) -> None:
    client = app_client(database, FakeSaveDialog(tmp_path / "one.csv"))
    query = "?start=2026-11-01&end=2026-11-30"
    page = text(client.get(EXPORT + query, follow_redirects=True))
    assert "Exported 1 expense to" in page


def test_export_keeps_to_the_date_range(database: Path, tmp_path: Path) -> None:
    target = tmp_path / "december.csv"
    client = app_client(database, FakeSaveDialog(target))
    client.get(EXPORT + "?start=2026-12-01&end=2026-12-31")
    lines = target.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) == 3
    assert "Lunch" not in target.read_text(encoding="utf-8-sig")


def test_a_chosen_file_that_exists_is_replaced(database: Path, tmp_path: Path) -> None:
    target = tmp_path / "old.csv"
    target.write_text("old contents", encoding="utf-8")
    app_client(database, FakeSaveDialog(target)).get(EXPORT)
    assert "old contents" not in target.read_text(encoding="utf-8-sig")
    assert "Train pass" in target.read_text(encoding="utf-8-sig")


def test_cancelling_saves_nothing_and_returns_to_the_page(
    database: Path, tmp_path: Path
) -> None:
    client = app_client(database, FakeSaveDialog(None))
    response = client.get(EXPORT)
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/import-export")
    page = text(client.get("/import-export"))
    assert "Exported" not in page
    assert list(tmp_path.glob("*.csv")) == []


def test_a_bad_date_is_refused_before_the_dialog(
    database: Path, tmp_path: Path
) -> None:
    dialog = FakeSaveDialog(tmp_path / "never.csv")
    response = app_client(database, dialog).get(EXPORT + "?start=2026-13-01")
    assert response.status_code == 400
    assert dialog.asked == []
    assert not (tmp_path / "never.csv").exists()


def test_a_file_that_cannot_be_written_says_nothing_was_saved(
    database: Path, tmp_path: Path
) -> None:
    target = tmp_path / "missing-folder" / "export.csv"
    response = app_client(database, FakeSaveDialog(target)).get(
        EXPORT + "?start=2026-12-01"
    )
    assert response.status_code == 500
    page = text(response)
    assert "Nothing was saved." in page
    assert 'role="alert"' in page
    assert 'value="2026-12-01"' in page
    assert not target.exists()
    assert list(tmp_path.rglob("*.tmp")) == []


def test_browser_mode_still_downloads(database: Path) -> None:
    response = build_app(database).test_client().get(EXPORT)
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].startswith("attachment")


def test_the_web_app_never_imports_the_desktop_package() -> None:
    code = (
        "import sys\n"
        "import pennytrack.web, pennytrack.web.pages, pennytrack.web.desktop\n"
        "print('pennytrack.desktop' in sys.modules)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "False"
