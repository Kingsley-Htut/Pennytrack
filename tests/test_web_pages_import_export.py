"""Tests for the Import / Export page (Step 25, FR-10, FR-20, ADR 0017)."""

import io
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.export import csv_bytes
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack.web.import_drafts import EXTENSION_KEY, ImportDrafts

TODAY = date(2026, 12, 17)
SAMPLE = (
    ("2026-11-10", "50.00", "Food", "Old groceries"),
    ("2026-12-01", "80.00", "Food", "Groceries"),
    ("2026-12-05", "30.00", "Transport", "Bus pass"),
)
HEADER = b"date,amount,category,description\r\n"
IMPORT_CSV = (
    HEADER + b"2026-12-03,12.00,Food,Lunch\r\n2026-12-04,6.50,Transport,Tram\r\n"
)
LUNCH = ("2026-12-03", "12.00", "Food", "Lunch")


def build_app(database: Path, **settings: object) -> Flask:
    """Build a test app with a fixed date. CSRF is off unless a test turns it on."""
    config = {"TESTING": True, "TODAY": lambda: TODAY, "WTF_CSRF_ENABLED": False}
    return create_app(database, {**config, **settings})


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def app(database: Path) -> Flask:
    return build_app(database)


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def seed(database: Path, rows: Iterable[tuple[str, str, str, str]]) -> None:
    """Store synthetic expenses directly, as EXP-0001, EXP-0002 and so on."""
    SqliteExpenseRepository(database).add_many(
        NewExpense(
            date=date.fromisoformat(day),
            amount=Decimal(amount),
            category=category,
            description=text,
        )
        for day, amount, category, text in rows
    )


def stored(database: Path) -> list[tuple[str, str, str]]:
    """Return the stored expenses as (ID, date, description)."""
    return [
        (expense.id, expense.date.isoformat(), expense.description)
        for expense in SqliteExpenseRepository(database).list_all()
    ]


def backups(database: Path) -> list[str]:
    return sorted(path.name for path in database.parent.glob("*.pre-import-*.bak"))


def text(response) -> str:
    return response.get_data(as_text=True)


def preview(
    client: FlaskClient, content: bytes, name: str = "expenses.csv", **fields: str
):
    data = {"file": (io.BytesIO(content), name), **fields}
    return client.post("/import-export/preview", data=data)


def draft_code(body: str) -> str:
    match = re.search(r'name="draft" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


def confirm(client: FlaskClient, code: str, include: str = "false", **fields: str):
    data = {"draft": code, "include_duplicates": include, **fields}
    return client.post("/import-export/import", data=data)


def table_rows(body: str, caption: str) -> list[str]:
    """Return the row numbers listed in the table with the given caption."""
    table = body.split(f"<caption>{caption}</caption>")[1].split("</table>")[0]
    return re.findall(r'<th scope="row">([0-9]+)</th>', table)


def buttons(body: str) -> list[str]:
    return re.findall(
        r'<button class="button [a-z-]+" type="submit">([^<]+)</button>', body
    )


def csrf_token(body: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


# The page ------------------------------------------------------------------


def test_import_export_link_appears_in_the_navigation(client: FlaskClient) -> None:
    body = text(client.get("/expenses"))
    assert body.count('<a href="/import-export">Import / Export</a>') == 2
    page = text(client.get("/import-export"))
    link = '<a href="/import-export" aria-current="page">Import / Export</a>'
    assert page.count(link) == 2


def test_page_has_an_export_form_and_an_import_form(client: FlaskClient) -> None:
    response = client.get("/import-export")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Import / Export - PennyTrack</title>" in body
    assert body.count("<h1>") == 1
    assert 'action="/import-export/export"' in body
    assert 'action="/import-export/preview#preview"' in body
    assert 'enctype="multipart/form-data"' in body
    assert '<label class="label" for="file">CSV file</label>' in body
    assert (
        "Choose a CSV file to preview it. Nothing is imported until you confirm."
        in body
    )
    assert "at most 5 MiB" in body
    assert "Preview of" not in body


def test_forms_show_a_busy_label_while_they_work(client: FlaskClient) -> None:
    body = text(preview(client, IMPORT_CSV))
    assert 'data-busy-label="Checking file..."' in body
    assert body.count('data-busy-label="Importing..."') == 1


def test_without_expenses_the_export_says_it_is_empty(client: FlaskClient) -> None:
    body = text(client.get("/import-export"))
    assert "There are no expenses yet" in body


def test_empty_expense_list_offers_the_import_page(client: FlaskClient) -> None:
    body = text(client.get("/expenses"))
    assert (
        '<a class="button button-secondary" href="/import-export">Import CSV</a>'
        in body
    )


# Export --------------------------------------------------------------------


def test_export_downloads_every_expense(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    response = client.get("/import-export/export")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    disposition = response.headers["Content-Disposition"]
    assert disposition == 'attachment; filename="pennytrack-export.csv"'
    assert response.data == csv_bytes(SqliteExpenseRepository(database).list_all())


def test_export_with_empty_dates_downloads_everything(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE)
    data = client.get("/import-export/export?start=&end=").data
    assert data == client.get("/api/export").data


def test_export_for_a_date_range_matches_the_api(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE)
    data = client.get("/import-export/export?start=2026-12-01&end=2026-12-31").data
    assert b"Groceries" in data
    assert b"Old groceries" not in data
    assert data == client.get("/api/export?start=2026-12-01&end=2026-12-31").data


def test_unreadable_export_date_shows_an_error_and_keeps_it(
    client: FlaskClient,
) -> None:
    response = client.get("/import-export/export?start=17/12/2026")
    body = text(response)
    assert response.status_code == 400
    assert '<div class="banner banner-error" role="alert">' in body
    assert "YYYY-MM-DD" in body
    assert 'value="17/12/2026"' in body


def test_export_range_that_runs_backwards_is_refused(client: FlaskClient) -> None:
    response = client.get("/import-export/export?start=2026-12-10&end=2026-12-01")
    assert response.status_code == 400
    assert "The start date cannot be after the end date." in text(response)


def test_unknown_export_parameters_are_refused(client: FlaskClient) -> None:
    response = client.get("/import-export/export?month=2026-12")
    assert response.status_code == 400
    assert "Unknown query parameters: month." in text(response)


# Preview -------------------------------------------------------------------


def test_preview_shows_counts_and_rows_and_saves_nothing(
    client: FlaskClient, database: Path
) -> None:
    response = preview(client, IMPORT_CSV)
    body = text(response)
    assert response.status_code == 200
    assert 'Preview of <span class="import-file-name">expenses.csv</span>' in body
    assert "Nothing has been imported yet." in body
    for count, words in (("2", "rows read"), ("2", "new"), ("0", "duplicates")):
        assert f'<span class="import-count">{count}</span> {words}' in body
    assert table_rows(body, "New expenses, in file order") == ["2", "3"]
    assert '<td class="amount">$6.50</td>' in body
    assert stored(database) == []
    assert backups(database) == []


def test_preview_without_a_file_asks_for_one(client: FlaskClient) -> None:
    for response in (
        client.post("/import-export/preview", data={}),
        preview(client, b"", name=""),
    ):
        body = text(response)
        assert response.status_code == 400
        assert "<title>Error: Import / Export - PennyTrack</title>" in body
        assert '<a href="#file">Choose a CSV file to preview.</a>' in body
        assert 'aria-invalid="true"' in body


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "The file is empty."),
        (HEADER, "The file has a header but no rows to import."),
        (b"\xff\xfedate,amount\r\n", "save it as &#39;CSV UTF-8&#39;"),
        (b"date,amount,category,notes\r\n", "Unexpected column(s)"),
        (b"a" * (MAX_IMPORT_BYTES + 1), "larger than the import limit"),
    ],
)
def test_a_file_that_cannot_be_read_is_explained(
    client: FlaskClient, database: Path, content: bytes, message: str
) -> None:
    response = preview(client, content)
    body = text(response)
    assert response.status_code == 400
    assert message in body
    assert 'class="field-error"' in body
    assert "Preview of" not in body
    assert stored(database) == []


def test_rows_with_errors_block_the_import(client: FlaskClient, app: Flask) -> None:
    content = IMPORT_CSV + b"2026-12-40,1.00,Food,Bad day\r\n2026-12-06,abc,Food,X\r\n"
    response = preview(client, content)
    body = text(response)
    assert response.status_code == 200
    assert "Nothing can be imported until every row is fixed." in body
    assert table_rows(
        body, "Rows with errors, in file order. Row 1 is the header."
    ) == [
        "4",
        "5",
    ]
    assert "Not a real calendar date" in body
    assert 'action="/import-export/import"' not in body
    assert len(app.extensions[EXTENSION_KEY]) == 0


def test_every_row_with_an_error_is_listed(client: FlaskClient) -> None:
    bad = b"".join(b"2026-13-01,1.00,Food,Bad %d\r\n" % n for n in range(60))
    body = text(preview(client, HEADER + bad))
    caption = "Rows with errors, in file order. Row 1 is the header."
    assert len(table_rows(body, caption)) == 60


def test_duplicates_are_listed_with_the_reason(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH])
    content = IMPORT_CSV + b"2026-12-04,6.50,transport,  TRAM \r\n"
    body = text(preview(client, content))
    assert table_rows(body, "Duplicates, in file order") == ["2", "4"]
    assert "<td>already stored as EXP-0001</td>" in body
    assert "<td>same as row 3</td>" in body
    assert table_rows(body, "New expenses, in file order") == ["3"]


def test_buttons_say_what_each_choice_imports(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH])
    body = text(preview(client, IMPORT_CSV))
    assert buttons(body)[-2:] == [
        "Import 1 new expense",
        "Import all 2, including 1 duplicate",
    ]
    assert 'name="include_duplicates" value="false"' in body
    assert 'name="include_duplicates" value="true"' in body


def test_without_duplicates_there_is_one_import_button(client: FlaskClient) -> None:
    body = text(preview(client, IMPORT_CSV))
    assert buttons(body)[-1] == "Import 2 expenses"
    assert "including" not in body
    assert body.count('action="/import-export/import"') == 1


def test_a_file_of_duplicates_can_still_be_imported_anyway(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH, ("2026-12-04", "6.50", "Transport", "Tram")])
    body = text(preview(client, IMPORT_CSV))
    assert "There are no new expenses in this file." in body
    assert buttons(body)[-1] == "Import 2 duplicates anyway"
    assert body.count('action="/import-export/import"') == 1


def test_preview_lists_the_first_50_new_rows(client: FlaskClient) -> None:
    rows = b"".join(b"2026-11-01,%d.00,Food,Item %d\r\n" % (n, n) for n in range(1, 61))
    body = text(preview(client, HEADER + rows))
    caption = "The first 50 of 60 new expenses, in file order"
    assert len(table_rows(body, caption)) == 50
    assert "10 more new expenses are not listed here." in body
    assert buttons(body)[-1] == "Import 60 expenses"


def test_preview_escapes_user_text(client: FlaskClient) -> None:
    content = HEADER + b"2026-12-03,1.00,<b>Food</b>,<script>x</script>\r\n"
    body = text(preview(client, content, name="<b>bank&co.csv"))
    assert "<script>x</script>" not in body
    assert "&lt;script&gt;x&lt;/script&gt;" in body
    assert "&lt;b&gt;Food&lt;/b&gt;" in body
    assert "&lt;b&gt;bank&amp;co.csv" in body


def test_preview_shows_only_the_file_name(client: FlaskClient) -> None:
    body = text(preview(client, IMPORT_CSV, name="folder/bank.csv"))
    assert 'Preview of <span class="import-file-name">bank.csv</span>' in body


# Import --------------------------------------------------------------------


def test_importing_saves_every_row_and_says_so(
    client: FlaskClient, database: Path
) -> None:
    code = draft_code(text(preview(client, IMPORT_CSV)))
    response = confirm(client, code)
    assert response.status_code == 302
    assert response.headers["Location"] == "/expenses"
    assert stored(database) == [
        ("EXP-0001", "2026-12-03", "Lunch"),
        ("EXP-0002", "2026-12-04", "Tram"),
    ]
    assert backups(database) == ["test.db.pre-import-0001.bak"]
    body = text(client.get("/expenses"))
    assert (
        "Imported 2 expenses (EXP-0001 to EXP-0002). Your database was backed up "
        "first as test.db.pre-import-0001.bak."
    ) in body


def test_importing_skips_duplicates_by_default(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH])
    code = draft_code(text(preview(client, IMPORT_CSV)))
    response = confirm(client, code, "false")
    assert response.status_code == 302
    assert [row[2] for row in stored(database)] == ["Lunch", "Tram"]
    body = text(client.get("/expenses"))
    assert "Imported 1 expense (EXP-0002). 1 duplicate was skipped." in body


def test_importing_can_include_the_duplicates(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH])
    code = draft_code(text(preview(client, IMPORT_CSV)))
    confirm(client, code, "true")
    assert [row[2] for row in stored(database)] == ["Lunch", "Lunch", "Tram"]
    body = text(client.get("/expenses"))
    assert "Imported 2 expenses (EXP-0002 to EXP-0003), including 1 duplicate." in body


def test_a_preview_can_be_imported_only_once(
    client: FlaskClient, database: Path
) -> None:
    code = draft_code(text(preview(client, IMPORT_CSV)))
    assert confirm(client, code).status_code == 302
    again = confirm(client, code)
    assert again.status_code == 400
    assert "This preview is no longer available, so nothing was imported." in text(
        again
    )
    assert len(stored(database)) == 2


def test_an_unknown_preview_imports_nothing(
    client: FlaskClient, database: Path
) -> None:
    response = confirm(client, "made-up-code")
    assert response.status_code == 400
    assert "Choose the file again to preview it." in text(response)
    assert stored(database) == []
    assert backups(database) == []


def test_a_preview_expires_after_an_hour(app: Flask, database: Path) -> None:
    clock = {"now": 0.0}
    app.extensions[EXTENSION_KEY] = ImportDrafts(clock=lambda: clock["now"])
    client = app.test_client()
    code = draft_code(text(preview(client, IMPORT_CSV)))
    clock["now"] = 3600.0
    assert confirm(client, code).status_code == 400
    assert stored(database) == []


def test_changed_expenses_show_a_new_preview_and_import_nothing(
    client: FlaskClient, database: Path
) -> None:
    code = draft_code(text(preview(client, IMPORT_CSV)))
    seed(database, [LUNCH])
    response = confirm(client, code)
    body = text(response)
    assert response.status_code == 409
    assert "Your expenses changed after the preview, so nothing was imported." in body
    assert table_rows(body, "Duplicates, in file order") == ["2"]
    assert stored(database) == [("EXP-0001", "2026-12-03", "Lunch")]
    new_code = draft_code(body)
    assert not new_code == code
    assert confirm(client, new_code).status_code == 302
    assert [row[2] for row in stored(database)] == ["Lunch", "Tram"]


def test_include_duplicates_must_be_true_or_false(
    client: FlaskClient, database: Path
) -> None:
    code = draft_code(text(preview(client, IMPORT_CSV)))
    response = confirm(client, code, "maybe")
    assert response.status_code == 400
    assert "must be true or false" in text(response)
    assert stored(database) == []
    # A refused choice does not use up the preview.
    assert confirm(client, code).status_code == 302


def test_choosing_to_import_nothing_changes_nothing(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [LUNCH, ("2026-12-04", "6.50", "Transport", "Tram")])
    code = draft_code(text(preview(client, IMPORT_CSV)))
    response = confirm(client, code, "false")
    assert response.status_code == 400
    assert "There is nothing to import from this file, so nothing changed." in text(
        response
    )
    assert len(stored(database)) == 2
    assert backups(database) == []


# Safety --------------------------------------------------------------------


def test_changes_without_the_token_are_refused(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = preview(client, IMPORT_CSV)
    assert response.status_code == 400
    assert "This form has expired" in text(response)
    response = confirm(client, "made-up-code")
    assert response.status_code == 400
    assert stored(database) == []


def test_forms_carry_a_working_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    token = csrf_token(text(client.get("/import-export")))
    body = text(preview(client, IMPORT_CSV, csrf_token=token))
    assert "Preview of" in body
    response = confirm(client, draft_code(body), csrf_token=csrf_token(body))
    assert response.status_code == 302
    assert len(stored(database)) == 2


def test_get_requests_never_change_data(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    client.get("/import-export")
    client.get("/import-export/export")
    assert client.get("/import-export/preview").status_code == 405
    assert client.get("/import-export/import").status_code == 405
    assert len(stored(database)) == 3
    assert backups(database) == []


def test_every_address_in_the_page_is_local(client: FlaskClient) -> None:
    body = text(preview(client, IMPORT_CSV))
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]
