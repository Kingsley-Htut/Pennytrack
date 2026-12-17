"""Tests for the dashboard page at / (Step 24)."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pennytrack.budget_service import BudgetService
from pennytrack.budgets import Month
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

TODAY = date(2026, 12, 17)
DECEMBER = Month(2026, 12)
EXPENSES = (
    ("2026-12-01", "400.00", "Food", "Groceries"),
    ("2026-12-05", "12.50", "Food", "Lunch"),
    ("2026-12-02", "230.00", "Transport", "Train pass"),
    ("2026-12-03", "210.00", "Shopping", "Shoes"),
    ("2026-11-03", "300.00", "Food", "Groceries"),
    ("2026-11-20", "80.00", "Transport", "Train"),
    ("2026-07-10", "1500.00", "Shopping", "Laptop"),
)


def build_app(database: Path) -> Flask:
    """Build a test app on a temporary database, with today fixed."""
    return create_app(database, {"TESTING": True, "TODAY": lambda: TODAY})


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def client(database: Path) -> FlaskClient:
    return build_app(database).test_client()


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


def budgets(database: Path) -> BudgetService:
    store = SqliteExpenseRepository(database)
    return BudgetService(store, store)


@pytest.fixture
def full(client: FlaskClient, database: Path) -> FlaskClient:
    """Expenses in three months, an overall budget and two category budgets."""
    seed(database, EXPENSES)
    service = budgets(database)
    service.set_budget(None, Decimal("1500.00"), DECEMBER)
    service.set_budget("Food", Decimal("500.00"), DECEMBER)
    service.set_budget("Shopping", Decimal("150.00"), DECEMBER)
    return client


def text(response) -> str:
    return response.get_data(as_text=True)


def section(body: str, title_id: str) -> str:
    """Return one dashboard section, from its heading to the next chart.

    Budget cards are sections too, so the first closing tag is not the end.
    """
    start = body.index(f'id="{title_id}"')
    end = body.find('<section class="card chart-card"', start)
    return body[start:] if end == -1 else body[start:end]


def table_rows(html: str) -> list[tuple[str, ...]]:
    """Return each body row of the tables in ``html`` as plain cell text."""
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", html, flags=re.DOTALL):
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.DOTALL)
        rows.append(tuple(cell.strip() for cell in cells))
    return rows


# Layout and navigation -------------------------------------------------------


def test_dashboard_is_the_home_page(client: FlaskClient) -> None:
    response = client.get("/")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Dashboard - PennyTrack</title>" in body
    assert body.count("<h1>") == 1
    assert body.count('<a href="/" aria-current="page">Dashboard</a>') == 2
    assert '<a class="brand" href="/">PennyTrack</a>' in body


def test_dashboard_comes_first_in_the_navigation(client: FlaskClient) -> None:
    body = text(client.get("/expenses"))
    assert body.index(">Dashboard</a>") < body.index(">Expenses</a>")


def test_form_shows_the_default_months(client: FlaskClient) -> None:
    body = text(client.get("/"))
    for name, value in (
        ("month", "2026-12"),
        ("compare", "2026-11"),
        ("from", "2026-01"),
        ("to", "2026-12"),
    ):
        assert f'id="{name}" name="{name}" value="{value}"' in body


# An empty database -----------------------------------------------------------


def test_empty_dashboard_shows_designed_empty_states(client: FlaskClient) -> None:
    body = text(client.get("/"))
    assert '<p class="card-figure">$0.00</p>' in body
    assert "No expenses this month" in body
    assert "Nothing recorded for December 2026." in body
    assert 'href="/expenses/new">Add expense</a>' in body
    assert "No expenses from January 2026 to December 2026." in body
    assert "Nothing recorded in December 2026 or November 2026." in body
    assert "No budgets apply in December 2026." in body
    assert "Budgets that need attention" not in body
    assert "<table" not in body


# Figures and alerts ----------------------------------------------------------


def test_summary_cards_show_this_months_figures(full: FlaskClient) -> None:
    body = text(full.get("/"))
    figures = re.findall(r'<p class="card-figure">([^<]+)</p>', body)
    assert figures == ["$852.50", "4", "$213.13"]


def test_overall_budget_card_shows_its_status(full: FlaskClient) -> None:
    card = (
        text(full.get("/")).split("<h2>Overall budget</h2>")[1].split("</section>")[0]
    )
    assert "status-badge-ok" in card
    assert "$852.50 of $1,500.00 (56%), $647.50 left" in card


def test_without_an_overall_budget_the_card_offers_one(client, database) -> None:
    seed(database, EXPENSES)
    body = text(client.get("/"))
    assert "No overall budget in December 2026." in body
    assert 'href="/budgets/set?budget=overall&amp;month=2026-12"' in body


def test_alerts_list_only_budgets_that_need_attention(full: FlaskClient) -> None:
    alerts = section(text(full.get("/")), "attention-title")
    assert "2 of 3 budgets need attention in December 2026." in alerts
    assert "$412.50 of $500.00 (82%), $87.50 left" in alerts
    assert "$210.00 of $150.00 (140%), $60.00 over" in alerts
    assert "Overall monthly budget" not in alerts
    assert 'href="/budgets?month=2026-12"' in alerts


def test_alerts_say_when_every_budget_is_fine(client, database) -> None:
    seed(database, EXPENSES)
    budgets(database).set_budget("Food", Decimal("9000.00"), DECEMBER)
    alerts = section(text(client.get("/")), "attention-title")
    assert "The only budget is within its limit in December 2026." in alerts
    assert "attention-list" not in alerts


# Charts ----------------------------------------------------------------------


def test_category_chart_has_a_finding_bars_and_a_table(full: FlaskClient) -> None:
    chart = section(text(full.get("/")), "categories-title")
    assert "Food was the largest category in December 2026: $412.50 of $852.50" in chart
    assert '<ul class="chart-rows" aria-hidden="true">' in chart
    assert 'width="100.00"' in chart
    assert table_rows(chart)[1:] == [
        ("Food", "2", "$412.50"),
        ("Transport", "1", "$230.00"),
        ("Shopping", "1", "$210.00"),
    ]


def test_more_than_six_categories_are_grouped_in_the_chart_only(client, database):
    seed(
        database,
        [(f"2026-12-0{n}", f"{n}.00", f"Cat {n}", "x") for n in range(1, 9)],
    )
    chart = section(text(client.get("/")), "categories-title")
    assert '<span class="chart-label">3 other categories</span>' in chart
    assert chart.count('<li class="chart-row">') == 6
    assert len(table_rows(chart)) == 1 + 8


def test_spending_over_time_fills_every_month(full: FlaskClient) -> None:
    chart = section(text(full.get("/")), "trend-title")
    rows = table_rows(chart)[1:]
    assert len(rows) == 12
    assert rows[0] == ("January 2026", "0", "$0.00")
    assert rows[6] == ("July 2026", "1", "$1,500.00")
    assert rows[-1] == ("December 2026", "4", "$852.50")
    assert "$2,732.50 spent from January 2026 to December 2026." in chart
    assert "The highest month was July 2026, at $1,500.00." in chart


def test_comparison_lists_both_months_and_the_change(full: FlaskClient) -> None:
    chart = section(text(full.get("/")), "compare-title")
    assert "December 2026: $852.50 spent, $472.50 more than in November 2026." in chart
    rows = table_rows(chart)
    assert rows[0] == ("Category", "December 2026", "November 2026", "Change")
    assert ("Food", "$412.50", "$300.00", "+$112.50") in rows
    assert ("Transport", "$230.00", "$80.00", "+$150.00") in rows
    assert rows[-1] == ("All categories", "$852.50", "$380.00", "+$472.50")
    assert 'class="chart-bar chart-series-2"' in chart


def test_budget_progress_reuses_the_budget_cards_without_links(full) -> None:
    chart = section(text(full.get("/")), "progress-title")
    assert chart.count('class="budget-bar budget-bar-') == 3
    assert "Edit " not in chart
    assert 'id="dashboard-bar-3-hatch"' in chart


def test_chart_bars_are_hidden_from_screen_readers(full: FlaskClient) -> None:
    body = text(full.get("/"))
    tags = re.findall(r'<svg class="chart-bar[^>]*>', body)
    assert tags
    assert all('aria-hidden="true"' in tag for tag in tags)


# Choosing months -------------------------------------------------------------


def test_other_months_can_be_chosen(full: FlaskClient) -> None:
    body = text(full.get("/?month=2026-11&compare=2026-07&from=2026-06&to=2026-08"))
    assert '<p class="eyebrow">November 2026</p>' in body
    assert "November 2026: $380.00 spent, $1,120.00 less than in July 2026." in body
    trend = table_rows(section(body, "trend-title"))[1:]
    assert [row[0] for row in trend] == ["June 2026", "July 2026", "August 2026"]


def test_empty_fields_use_the_defaults(full: FlaskClient) -> None:
    body = text(full.get("/?month=&compare=&from=&to="))
    assert '<p class="eyebrow">December 2026</p>' in body


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("month=2026-13", "Query parameter &#39;month&#39;: Not a real month"),
        ("compare=soon", "Query parameter &#39;compare&#39;: Month must be in"),
        ("from=2026-12&to=2026-01", "The first month cannot be after the last month."),
        (
            "from=2024-12&to=2026-12",
            "Choose 24 months or fewer for spending over time.",
        ),
        ("colour=red", "Unknown query parameters: colour."),
    ],
)
def test_unreadable_months_show_an_error(full, query: str, message: str) -> None:
    response = full.get(f"/?{query}")
    body = text(response)
    assert response.status_code == 400
    assert '<div class="banner banner-error" role="alert">' in body
    assert message in body
    assert "chart-rows" not in body


def test_unreadable_months_keep_what_was_typed(client: FlaskClient) -> None:
    body = text(client.get("/?month=2026-13&to=2026-12"))
    assert 'id="month" name="month" value="2026-13"' in body
    assert 'id="to" name="to" value="2026-12"' in body


# Safety ----------------------------------------------------------------------


def test_dashboard_escapes_category_names(client, database) -> None:
    seed(database, [("2026-12-01", "5.00", "<b>Fun</b>", "x")])
    body = text(client.get("/"))
    assert "<b>Fun" not in body
    assert '<span class="chart-label">&lt;b&gt;Fun&lt;/b&gt;</span>' in body


def test_viewing_the_dashboard_changes_nothing(full, database) -> None:
    store = SqliteExpenseRepository(database)
    before = (store.list_all(), store.list_budget_changes())
    full.get("/")
    full.get("/?month=2026-11")
    assert (store.list_all(), store.list_budget_changes()) == before


def test_every_address_in_the_dashboard_is_local(full: FlaskClient) -> None:
    body = text(full.get("/"))
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]
