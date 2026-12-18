"""Journey: a 1.0 user moves their data into 2.0 (FR-12, FR-23, ADR 0009).

The user has a 1.0 JSON file. They run "pennytrack migrate-json", then use
the menu, the web pages and the JSON API on the new database. Every one of
them must show the same expenses and the same totals as the JSON file, which
is never changed. All data is synthetic.
"""

import io
import json
import shutil
import sys
from pathlib import Path

import pytest
from flask import Flask
from helpers import add_expense, browser, text

from pennytrack.cli import main
from pennytrack.reporting import summarise, totals_by_category, totals_by_month
from pennytrack.storage import JsonExpenseRepository
from pennytrack.web import server as web_server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"

# As a 1.0 file looks after some deletes: IDs with gaps, an amount typed as
# "12.5", accented text, and a category typed in lower case.
RECORDS = (
    ("EXP-0001", "2026-10-03", "45.90", "Food", "Weekly groceries"),
    ("EXP-0002", "2026-10-05", "12.5", "Transport", "Tram top-up"),
    ("EXP-0004", "2026-11-14", "18.75", "food", "Caf\u00e9 au lait"),
    ("EXP-0007", "2026-12-01", "1200.00", "Housing", "December rent"),
)
IDS = ["EXP-0001", "EXP-0002", "EXP-0004", "EXP-0007"]


def write_json(path: Path) -> bytes:
    """Write the synthetic 1.0 file and return its exact bytes."""
    records = [
        {
            "id": expense_id,
            "date": day,
            "amount": amount,
            "category": category,
            "description": description,
        }
        for expense_id, day, amount, category, description in RECORDS
    ]
    document = json.dumps({"version": 1, "expenses": records}, indent=2)
    path.write_text(document + "\n", encoding="utf-8")
    return path.read_bytes()


def migrate(json_file: Path, database: Path) -> int:
    return main(
        ["migrate-json", "--json-file", str(json_file), "--db-file", str(database)]
    )


def groups(totals: list, label: str) -> list[dict[str, object]]:
    """Write reporting totals the way the API does."""
    return [
        {label: group.label, "count": group.count, "total": f"{group.total:.2f}"}
        for group in totals
    ]


@pytest.fixture
def migrated(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Run the migration on the synthetic file and return the new database."""
    database = tmp_path / "pennytrack.db"
    write_json(tmp_path / "expenses.json")
    assert migrate(tmp_path / "expenses.json", database) == 0
    capsys.readouterr()
    return database


class FakeServer:
    """Stands in for Waitress: its run() returns at once, like after Ctrl+C."""

    def __init__(self, app: Flask, port: int) -> None:
        self.app = app
        self.effective_port = port

    def run(self) -> None:
        pass

    def close(self) -> None:
        pass


# --- The migration and its report ---


def test_the_report_names_what_was_copied_and_the_json_is_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    json_file = tmp_path / "expenses.json"
    original = write_json(json_file)
    assert migrate(json_file, tmp_path / "pennytrack.db") == 0
    out = capsys.readouterr().out
    assert "Migration complete. Your 1.0 JSON file was not changed." in out
    assert "Expenses:     4" in out
    assert "Total:        1277.15" in out
    assert "IDs:          EXP-0001 to EXP-0007" in out
    assert json_file.read_bytes() == original
    backup = tmp_path / "expenses.json.pre-sqlite.bak"
    assert backup.read_bytes() == original


def test_the_api_shows_every_expense_exactly_as_in_the_json(migrated: Path) -> None:
    listed = browser(migrated).get("/api/expenses").get_json()
    assert listed["total"] == 4
    assert [item["id"] for item in listed["expenses"]] == IDS
    assert listed["expenses"][1]["amount"] == "12.50"
    assert listed["expenses"][2] == {
        "id": "EXP-0004",
        "date": "2026-11-14",
        "amount": "18.75",
        "category": "food",
        "description": "Caf\u00e9 au lait",
    }


def test_the_reports_match_the_1_0_calculations_on_the_json(
    tmp_path: Path, migrated: Path
) -> None:
    original = JsonExpenseRepository(tmp_path / "expenses.json").load()
    report = browser(migrated).get("/api/reports").get_json()
    summary = summarise(original)
    assert report["summary"]["count"] == summary.count == 4
    assert report["summary"]["total"] == f"{summary.total:.2f}" == "1277.15"
    assert report["by_category"] == groups(totals_by_category(original), "category")
    assert report["by_month"] == groups(totals_by_month(original), "month")
    # Food and food are one category, named as the lowest-numbered expense.
    assert report["by_category"][1] == {
        "category": "Food",
        "count": 2,
        "total": "64.65",
    }


def test_the_pages_show_the_migrated_expenses(migrated: Path) -> None:
    client = browser(migrated)
    expenses = text(client.get("/expenses"))
    for expense_id in IDS:
        assert expense_id in expenses
    assert "Caf\u00e9 au lait" in expenses
    assert "$1,277.15" in text(client.get("/reports"))
    assert "$1,200.00" in text(client.get("/"))


def test_new_expenses_continue_after_the_highest_migrated_id(migrated: Path) -> None:
    client = browser(migrated)
    assert add_expense(client, "2026-12-16", "4.50", "Food", "Coffee") == "EXP-0008"
    assert client.get("/api/expenses").get_json()["total"] == 5


def test_the_menu_lists_the_migrated_expenses(
    migrated: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("2\n9\n"))
    assert main(["--data-file", str(migrated)]) == 0
    out = capsys.readouterr().out
    assert "4 expenses." in out
    assert "Caf\u00e9 au lait" in out
    assert "12.50" in out


def test_a_second_migration_is_refused_and_changes_nothing(
    tmp_path: Path, migrated: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    json_file = tmp_path / "expenses.json"
    before = browser(migrated).get("/api/expenses").get_json()
    json_bytes = json_file.read_bytes()

    assert migrate(json_file, migrated) == 1
    captured = capsys.readouterr()
    assert "already contains 4 expense(s), so nothing was changed" in captured.err
    assert captured.out == ""
    assert browser(migrated).get("/api/expenses").get_json() == before
    assert json_file.read_bytes() == json_bytes
    backups = sorted(path.name for path in tmp_path.glob("expenses.json.pre-sqlite*"))
    assert backups == ["expenses.json.pre-sqlite.bak"]


# --- The whole upgrade with the default locations ---


def test_an_existing_user_is_guided_from_json_to_the_web_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "home" / ".pennytrack"
    folder.mkdir(parents=True)
    database = folder / "pennytrack.db"
    write_json(folder / "expenses.json")
    monkeypatch.setattr("pennytrack.cli.default_database_path", lambda: database)
    monkeypatch.setattr(
        "pennytrack.cli.default_data_path", lambda: folder / "expenses.json"
    )
    servers: list[FakeServer] = []

    def fake_open(app: Flask, port: int) -> FakeServer:
        servers.append(FakeServer(app, port))
        return servers[-1]

    monkeypatch.setattr(web_server, "open_server", fake_open)

    # Before the migration, both the menu and the web app point to it.
    assert main([]) == 1
    assert "pennytrack migrate-json" in capsys.readouterr().err
    assert main(["serve"]) == 1
    assert "migrate-json" in capsys.readouterr().err
    assert servers == []
    assert not database.exists()

    assert main(["migrate-json"]) == 0
    assert f"Database:     {database}" in capsys.readouterr().out

    # After it, the web app serves the migrated data...
    assert main(["serve"]) == 0
    assert "PennyTrack stopped." in capsys.readouterr().out
    listed = servers[0].app.test_client().get("/api/expenses").get_json()
    assert [item["id"] for item in listed["expenses"]] == IDS

    # ...and the menu opens on the same database.
    monkeypatch.setattr(sys, "stdin", io.StringIO("2\n9\n"))
    assert main([]) == 0
    out = capsys.readouterr().out
    assert f"Database: {database}" in out
    assert "4 expenses." in out


# --- The sample data shipped in examples/ ---


def test_the_sample_file_migrates_with_the_totals_in_the_demo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A copy, so the migration's backup is not written into the repository.
    json_file = tmp_path / "sample_expenses.json"
    shutil.copyfile(EXAMPLES / "sample_expenses.json", json_file)
    assert migrate(json_file, tmp_path / "demo.db") == 0
    capsys.readouterr()
    report = browser(tmp_path / "demo.db").get("/api/reports").get_json()
    # The same figures as the report in docs/demo.md.
    assert report["summary"]["count"] == 13
    assert report["summary"]["total"] == "4020.04"
    assert [month["total"] for month in report["by_month"]] == [
        "1350.80",
        "1370.69",
        "1298.55",
    ]
