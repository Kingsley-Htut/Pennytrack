"""Journey: bringing expenses in from CSV and taking them out again.

Covers FR-10, FR-20 and the CSV rules in section 7 of the requirements: the
command-line import and the Import / Export page give the same results, one
bad row changes nothing anywhere, and a PennyTrack export imports into a new
database unchanged (ADR 0004, ADR 0010, ADR 0017). All data is synthetic.
"""

import csv
import io
from decimal import Decimal
from pathlib import Path

import pytest
from helpers import (
    add_expense,
    api_headers,
    browser,
    csv_file,
    draft_code,
    follow,
    form_token,
    import_backups,
    preview_file,
    seed,
    stored,
    text,
)

from pennytrack.cli import main

LUNCH = "2026-12-03,12.00,Food,Lunch"
TRAM = "2026-12-04,6.50,Transport,Tram"
BAD_DATE = "2026-13-01,5.00,Food,Not a real date"


def import_csv(path: Path, database: Path, *options: str) -> int:
    return main(["import-csv", str(path), "--db-file", str(database), *options])


def csv_rows(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))


# --- The command line, then the web app ---


def test_a_dry_run_saves_nothing_and_apply_shows_in_the_web_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "test.db"
    upload = tmp_path / "new.csv"
    upload.write_bytes(csv_file(LUNCH, TRAM))

    assert import_csv(upload, database) == 0
    assert "This was a preview. Nothing was saved." in capsys.readouterr().out
    assert not database.exists()

    assert import_csv(upload, database, "--apply") == 0
    out = capsys.readouterr().out
    assert "No backup was needed: the database did not exist yet." in out
    assert "Imported 2 expenses (EXP-0001 to EXP-0002)." in out

    client = browser(database)
    listed = client.get("/api/expenses").get_json()["expenses"]
    assert [(e["id"], e["description"]) for e in listed] == [
        ("EXP-0001", "Lunch"),
        ("EXP-0002", "Tram"),
    ]
    page = text(client.get("/expenses"))
    assert "Lunch" in page
    assert "Tram" in page


def test_importing_the_same_file_again_skips_its_duplicates_unless_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "test.db"
    upload = tmp_path / "new.csv"
    upload.write_bytes(csv_file(LUNCH, TRAM))
    assert import_csv(upload, database, "--apply") == 0
    capsys.readouterr()

    assert import_csv(upload, database, "--apply") == 0
    out = capsys.readouterr().out
    assert "Duplicates: 2 (skipped)" in out
    assert "Nothing to import." in out
    assert import_backups(database) == []

    assert import_csv(upload, database, "--apply", "--include-duplicates") == 0
    out = capsys.readouterr().out
    assert "Imported 2 expenses (EXP-0003 to EXP-0004)." in out
    assert import_backups(database) == ["test.db.pre-import-0001.bak"]
    assert len(stored(database)) == 4


# --- The Import / Export page, with CSRF protection on ---


def test_a_previewed_file_is_imported_once_through_the_page(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    client = browser(database)
    add_expense(client, "2026-12-03", "12.00", "Food", "Lunch")

    body = text(preview_file(client, csv_file(LUNCH, TRAM)))
    assert "Import 1 new expense" in body
    assert "Import all 2, including 1 duplicate" in body
    code = draft_code(body)
    assert len(stored(database)) == 1

    fields = {
        "csrf_token": form_token(body),
        "draft": code,
        "include_duplicates": "false",
    }
    page = follow(client, client.post("/import-export/import", data=fields))
    assert "Imported 1 expense (EXP-0002). 1 duplicate was skipped." in page
    assert "backed up first as test.db.pre-import-0001.bak" in page
    assert import_backups(database) == ["test.db.pre-import-0001.bak"]
    assert [row[4] for row in stored(database)] == ["Lunch", "Tram"]

    again = client.post("/import-export/import", data=fields)
    assert again.status_code == 400
    assert "This preview is no longer available" in text(again)
    assert len(stored(database)) == 2


def test_choosing_to_include_duplicates_imports_them_too(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    client = browser(database)
    add_expense(client, "2026-12-03", "12.00", "Food", "Lunch")
    body = text(preview_file(client, csv_file(LUNCH, TRAM)))
    fields = {
        "csrf_token": form_token(body),
        "draft": draft_code(body),
        "include_duplicates": "true",
    }
    page = follow(client, client.post("/import-export/import", data=fields))
    assert "Imported 2 expenses (EXP-0002 to EXP-0003), including 1 duplicate." in page
    assert [row[4] for row in stored(database)] == ["Lunch", "Lunch", "Tram"]


# --- One bad row blocks the import everywhere ---


def test_one_bad_row_changes_nothing_on_the_command_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "test.db"
    seed(database, [("2026-12-01", "4.50", "Food", "Coffee")])
    upload = tmp_path / "bad.csv"
    upload.write_bytes(csv_file(LUNCH, BAD_DATE, TRAM))
    before = stored(database)

    assert import_csv(upload, database, "--apply") == 1
    out = capsys.readouterr().out
    assert "Errors: 1" in out
    assert "Row 3:" in out
    assert "nothing is imported until every row is fixed" in out
    assert stored(database) == before
    assert import_backups(database) == []


def test_one_bad_row_changes_nothing_on_the_page(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    seed(database, [("2026-12-01", "4.50", "Food", "Coffee")])
    client = browser(database)
    before = stored(database)

    response = preview_file(client, csv_file(LUNCH, BAD_DATE, TRAM))
    assert response.status_code == 200
    body = text(response)
    assert "Nothing can be imported until every row is fixed." in body
    assert '<th scope="row">3</th>' in body
    assert 'name="draft"' not in body
    assert "Import 2" not in body
    assert stored(database) == before
    assert import_backups(database) == []


def test_one_bad_row_changes_nothing_through_the_api(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    seed(database, [("2026-12-01", "4.50", "Food", "Coffee")])
    client = browser(database)
    before = stored(database)
    content = csv_file(LUNCH, BAD_DATE, TRAM)

    preview = client.post(
        "/api/import/preview",
        data={"file": (io.BytesIO(content), "bad.csv")},
        headers=api_headers(client),
    ).get_json()
    assert preview["can_import"] is False
    assert [error["row"] for error in preview["errors"]] == [3]

    response = client.post(
        "/api/import",
        data={"file": (io.BytesIO(content), "bad.csv")},
        headers=api_headers(client),
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["title"] == "Import refused"
    assert stored(database) == before
    assert import_backups(database) == []


# --- Export, then import into a new database ---

# Text a spreadsheet would treat as a formula, accents, commas and quotes,
# and the smallest and largest amounts. Added out of date order on purpose.
AWKWARD = (
    ("2026-12-09", "999999999.99", "Housing", "Largest amount allowed"),
    ("2026-11-02", "0.01", "Food", "=1+2"),
    ("2026-11-02", "7.25", "Health", "+61 pharmacy order"),
    ("2026-12-01", "15.00", "Food", '-5% discount, "special" offer'),
    ("2026-10-20", "40.00", "Entertainment", "@home movie night"),
    ("2026-12-05", "3.80", "=Odd", "Caf\u00e9 cr\u00e8me \u2615"),
)


def test_an_export_imports_into_a_new_database_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = tmp_path / "first.db"
    client = browser(first)
    for row in AWKWARD:
        add_expense(client, *row)
    exported = client.get("/api/export").get_data()
    assert exported.startswith(b"\xef\xbb\xbf")
    assert b"'=1+2" in exported

    upload = tmp_path / "export.csv"
    upload.write_bytes(exported)
    second = tmp_path / "second.db"
    assert import_csv(upload, second, "--apply") == 0
    assert "Imported 6 expenses (EXP-0001 to EXP-0006)." in capsys.readouterr().out

    def contents(database: Path) -> list[tuple[str, str, str, str]]:
        return sorted(row[1:] for row in stored(database))

    assert contents(second) == contents(first)
    assert ("2026-11-02", "0.01", "Food", "=1+2") in contents(second)
    other = browser(second)
    assert other.get("/api/reports").get_json() == client.get("/api/reports").get_json()
    # The new database's export lists the same rows in the same order.
    assert csv_rows(other.get("/api/export").get_data()) == [
        {**row, "id": f"EXP-{number:04d}"}
        for number, row in enumerate(csv_rows(exported), start=1)
    ]


def test_a_date_range_export_agrees_with_the_report_for_that_range(
    tmp_path: Path,
) -> None:
    database = tmp_path / "test.db"
    client = browser(database)
    for row in AWKWARD:
        add_expense(client, *row)
    december = "start=2026-12-01&end=2026-12-31"
    rows = csv_rows(client.get(f"/api/export?{december}").get_data())
    report = client.get(f"/api/reports?{december}").get_json()["summary"]
    assert [row["date"] for row in rows] == ["2026-12-01", "2026-12-05", "2026-12-09"]
    assert len(rows) == report["count"]
    assert sum(Decimal(row["amount"]) for row in rows) == Decimal(report["total"])
    page = client.get(f"/import-export/export?{december}").get_data()
    assert page == client.get(f"/api/export?{december}").get_data()
