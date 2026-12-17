"""Tests for the Reports page at /reports (Step 24b, FR-08)."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app
from pennytrack.web.formatting import date_label

TODAY = date(2026, 12, 17)
EXPENSES = (
    ("2026-11-03", "300.00", "Food", "Groceries"),
    ("2026-11-20", "80.00", "Transport", "Train"),
    ("2026-12-01", "400.00", "Food", "Groceries"),
    ("2026-12-05", "12.50", "Food", "Lunch"),
    ("2026-12-02", "230.00", "Transport", "Train pass"),
    ("2025-06-10", "0.05", "Other", "Stamp"),
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def client(database: Path) -> FlaskClient:
    app = create_app(database, {"TESTING": True, "TODAY": lambda: TODAY})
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


@pytest.fixture
def full(client: FlaskClient, database: Path) -> FlaskClient:
    seed(database, EXPENSES)
    return client


def text(response) -> str:
    return response.get_data(as_text=True)


def figures(body: str) -> dict[str, str]:
    """Return the summary cards as {label: figure}."""
    pairs = re.findall(r'<h2>([^<]+)</h2>\s*<p class="card-figure">([^<]+)</p>', body)
    return dict(pairs)


def table_rows(body: str, caption: str) -> list[tuple[str, ...]]:
    """Return the body rows of the table with the given caption."""
    table = body.split(f"<caption>{caption}</caption>")[1].split("</table>")[0]
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.DOTALL)[1:]:
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.DOTALL)
        rows.append(tuple(cell.strip() for cell in cells))
    return rows


# Layout -------------------------------------------------------------------------


def test_reports_link_appears_after_budgets(client: FlaskClient) -> None:
    body = text(client.get("/reports"))
    assert body.count('<a href="/reports" aria-current="page">Reports</a>') == 2
    assert body.index(">Budgets</a>") < body.index(">Reports</a>")
    assert "<title>Reports - PennyTrack</title>" in body
    assert body.count("<h1>") == 1


def test_dates_are_written_in_words() -> None:
    assert date_label(date(2026, 12, 1)) == "1 December 2026"
    assert date_label(date(2027, 2, 28)) == "28 February 2027"


# The report -----------------------------------------------------------------------


def test_default_report_covers_all_expenses(full: FlaskClient) -> None:
    body = text(full.get("/reports"))
    assert '<p class="lead">All expenses</p>' in body
    assert figures(body) == {
        "Expenses": "6",
        "Total": "$1,022.55",
        "Average": "$170.43",
        "Smallest": "$0.05",
        "Largest": "$400.00",
    }


def test_category_totals_are_largest_first(full: FlaskClient) -> None:
    rows = table_rows(text(full.get("/reports")), "Totals by category, largest first")
    assert rows == [
        ("Food", "3", "$712.50"),
        ("Transport", "2", "$310.00"),
        ("Other", "1", "$0.05"),
    ]


def test_monthly_totals_list_only_months_with_expenses(full: FlaskClient) -> None:
    body = text(full.get("/reports"))
    rows = table_rows(body, "Totals by month, oldest first")
    assert rows == [
        ("June 2025", "1", "$0.05"),
        ("November 2026", "2", "$380.00"),
        ("December 2026", "3", "$642.50"),
    ]
    assert "Months with no expenses are not listed." in body


def test_a_date_range_limits_the_report(full: FlaskClient) -> None:
    body = text(full.get("/reports?start=2026-11-01&end=2026-11-30"))
    assert '<p class="lead">1 November 2026 to 30 November 2026</p>' in body
    assert figures(body)["Total"] == "$380.00"
    assert 'id="start" name="start" value="2026-11-01"' in body
    assert 'id="end" name="end" value="2026-11-30"' in body


@pytest.mark.parametrize(
    ("query", "title", "total"),
    [
        ("start=2026-12-01", "From 1 December 2026", "$642.50"),
        ("end=2025-12-31", "Up to 31 December 2025", "$0.05"),
        ("start=&end=", "All expenses", "$1,022.55"),
    ],
)
def test_open_ended_ranges(full, query: str, title: str, total: str) -> None:
    body = text(full.get(f"/reports?{query}"))
    assert f'<p class="lead">{title}</p>' in body
    assert figures(body)["Total"] == total


def test_quick_ranges_link_to_this_month_this_year_and_everything(full) -> None:
    body = text(full.get("/reports"))
    assert (
        '<a href="/reports?start=2026-12-01&amp;end=2026-12-31">This month</a>' in body
    )
    assert (
        '<a href="/reports?start=2026-01-01&amp;end=2026-12-31">This year</a>' in body
    )
    assert '<a href="/reports" aria-current="true">All expenses</a>' in body


def test_the_chosen_quick_range_is_marked(full: FlaskClient) -> None:
    body = text(full.get("/reports?start=2026-12-01&end=2026-12-31"))
    assert 'aria-current="true">This month</a>' in body
    assert body.count('aria-current="true"') == 1


def test_an_empty_range_says_so(full: FlaskClient) -> None:
    body = text(full.get("/reports?start=2030-01-01"))
    assert "No expenses in this date range." in body
    assert 'href="/reports">Show all expenses</a>' in body
    assert "<table" not in body


def test_no_expenses_at_all(client: FlaskClient) -> None:
    body = text(client.get("/reports"))
    assert "No expenses in this date range." in body
    assert "card-figure" not in body


# The download link ----------------------------------------------------------------


def test_download_link_keeps_the_range(full: FlaskClient) -> None:
    body = text(full.get("/reports?start=2026-11-01&end=2026-11-30"))
    link = '<a href="/api/export?start=2026-11-01&amp;end=2026-11-30">'
    assert link + "Download these expenses as CSV</a>" in body


def test_download_link_downloads_a_csv_file(full: FlaskClient) -> None:
    response = full.get("/api/export?start=2026-11-01&end=2026-11-30")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"].startswith("attachment;")


def test_without_a_range_the_download_covers_everything(full: FlaskClient) -> None:
    body = text(full.get("/reports"))
    assert '<a href="/api/export">Download these expenses as CSV</a>' in body


# Invalid input -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("start=2026-02-30", "Not a real calendar date"),
        ("end=31/12/2026", "Date must be in YYYY-MM-DD format"),
        ("start=2026-12-31&end=2026-01-01", "The start date cannot be after"),
        ("colour=red", "Unknown query parameters: colour."),
    ],
)
def test_unreadable_dates_show_an_error(full, query: str, message: str) -> None:
    response = full.get(f"/reports?{query}")
    body = text(response)
    assert response.status_code == 400
    assert '<div class="banner banner-error" role="alert">' in body
    assert message in body
    assert "card-figure" not in body


def test_unreadable_dates_keep_what_was_typed(client: FlaskClient) -> None:
    body = text(client.get("/reports?start=2026-02-30&end=2026-03-01"))
    assert 'id="start" name="start" value="2026-02-30"' in body
    assert 'id="end" name="end" value="2026-03-01"' in body


# Safety ----------------------------------------------------------------------------


def test_report_escapes_category_names(client, database) -> None:
    seed(database, [("2026-12-01", "5.00", "<b>Fun</b>", "x")])
    body = text(client.get("/reports"))
    assert "<b>Fun" not in body
    assert '<th scope="row">&lt;b&gt;Fun&lt;/b&gt;</th>' in body


def test_viewing_reports_changes_nothing(full, database) -> None:
    store = SqliteExpenseRepository(database)
    before = store.list_all()
    full.get("/reports")
    full.get("/reports?start=2026-12-01")
    assert store.list_all() == before


def test_every_address_in_the_report_is_local(full: FlaskClient) -> None:
    body = text(full.get("/reports"))
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]
