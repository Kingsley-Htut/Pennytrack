"""Tests for the budget pages: status, set, stop and history (Step 23)."""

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
EXPENSES = (
    ("2026-11-20", "99.00", "Food", "Last month"),
    ("2026-12-01", "400.00", "Food", "Groceries"),
    ("2026-12-05", "12.50", "Food", "Lunch"),
    ("2026-12-02", "230.00", "Transport", "Train pass"),
    ("2026-12-03", "210.00", "Shopping", "Shoes"),
)
DECEMBER = Month(2026, 12)
VALID = {"budget": "category:Food", "amount": "250.00", "month": "2027-01"}


def build_app(database: Path, **settings: object) -> Flask:
    """Build a test app with a fixed date. CSRF is off unless a test turns it on."""
    config = {"TESTING": True, "TODAY": lambda: TODAY, "WTF_CSRF_ENABLED": False}
    return create_app(database, {**config, **settings})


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


def service(database: Path) -> BudgetService:
    store = SqliteExpenseRepository(database)
    return BudgetService(store, store)


def set_budgets(database: Path) -> None:
    """Overall 1,500.00 (OK), Food 500.00 (Approaching), Transport 400.00 (OK)
    and Shopping 150.00 (Exceeded), all from December 2026."""
    budgets = service(database)
    budgets.set_budget(None, Decimal("1500.00"), DECEMBER)
    budgets.set_budget("Food", Decimal("500.00"), DECEMBER)
    budgets.set_budget("Transport", Decimal("400.00"), DECEMBER)
    budgets.set_budget("Shopping", Decimal("150.00"), DECEMBER)


def changes(database: Path) -> list[tuple[str | None, str, Decimal | None]]:
    """Return the stored budget changes as plain tuples."""
    return [
        (change.category, str(change.effective_from), change.amount)
        for change in service(database).list_changes()
    ]


def text(response) -> str:
    return response.get_data(as_text=True)


def card_titles(body: str) -> list[str]:
    return re.findall(r"<h3>([^<]+)</h3>", body)


@pytest.fixture
def full(client: FlaskClient, database: Path) -> FlaskClient:
    """A client whose database has expenses and four budgets."""
    seed(database, EXPENSES)
    set_budgets(database)
    return client


# The Budgets page -----------------------------------------------------------


def test_budgets_link_appears_in_the_navigation(client: FlaskClient) -> None:
    body = text(client.get("/budgets"))
    assert body.count('<a href="/budgets" aria-current="page">Budgets</a>') == 2
    assert body.index(">Expenses</a>") < body.index(">Budgets</a>")


def test_no_budgets_yet_invites_the_first_one(client: FlaskClient) -> None:
    response = client.get("/budgets")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Budgets - PennyTrack</title>" in body
    assert body.count("<h1>") == 1
    assert "No budgets yet. A budget shows how much of a limit you have used." in body
    assert 'href="/budgets/set?month=2026-12">Add budget</a>' in body
    assert "Budget changes" not in body


def test_page_defaults_to_the_current_month(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    assert "<h2>December 2026</h2>" in body
    assert 'type="month" id="month" name="month" value="2026-12"' in body


def test_overall_budget_comes_first_then_categories_by_name(full) -> None:
    body = text(full.get("/budgets"))
    assert card_titles(body) == [
        "Overall monthly budget",
        "Food",
        "Shopping",
        "Transport",
    ]


@pytest.mark.parametrize(
    "label",
    [
        "$852.50 of $1,500.00 (56%), $647.50 left",
        "$412.50 of $500.00 (82%), $87.50 left",
        "$210.00 of $150.00 (140%), $60.00 over",
        "$230.00 of $400.00 (57%), $170.00 left",
    ],
)
def test_each_budget_shows_spent_budget_percent_and_remaining(full, label) -> None:
    assert f'<p class="budget-figures">{label}</p>' in text(full.get("/budgets"))


def test_status_is_a_word_and_a_shape(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    assert body.count('class="status-badge status-badge-ok"') == 2
    assert body.count('class="status-badge status-badge-approaching"') == 1
    assert body.count('class="status-badge status-badge-exceeded"') == 1
    for word in ("OK", "Approaching", "Exceeded"):
        assert f'<span class="visually-hidden">Status: </span>{word}</span>' in body
    # The warning triangle and the cross square from the shared icons.
    assert 'd="M10 2.5L18.5 17.5H1.5z"' in body
    assert 'd="M7 7l6 6M13 7l-6 6"' in body


def test_only_an_exceeded_bar_is_hatched(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    assert body.count("<pattern ") == 1
    assert 'fill="url(#budget-bar-2-hatch)"' in body
    assert '<pattern id="budget-bar-2-hatch"' in body
    assert 'class="budget-bar budget-bar-exceeded"' in body


def test_bars_are_hidden_from_screen_readers(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    bars = re.findall(r'<svg class="budget-bar [^>]*>', body)
    assert len(bars) == 4
    assert all('aria-hidden="true"' in tag for tag in bars)


def test_cards_link_to_edit_and_stop_each_budget(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    assert (
        '<a href="/budgets/set?budget=overall&amp;month=2026-12">'
        "Edit overall budget</a>" in body
    )
    assert (
        '<a href="/budgets/stop?budget=category:Food&amp;month=2026-12">'
        "Stop Food budget</a>" in body
    )


def test_spending_from_other_months_does_not_count(client, database) -> None:
    seed(database, EXPENSES)
    service(database).set_budget("Food", Decimal("100.00"), Month(2026, 11))
    body = text(client.get("/budgets?month=2026-11"))
    assert "$99.00 of $100.00 (99%), $1.00 left" in body


def test_a_month_before_any_budget_says_so(full: FlaskClient) -> None:
    body = text(full.get("/budgets?month=2026-11"))
    assert "No budgets apply in November 2026." in body
    assert "<h3>" not in body
    assert "Budget changes" in body


def test_month_links_go_back_and_forward(full: FlaskClient) -> None:
    body = text(full.get("/budgets"))
    assert '<a href="/budgets?month=2026-11" rel="prev">Previous month</a>' in body
    assert '<a href="/budgets?month=2027-01" rel="next">Next month</a>' in body
    assert "This month</a>" not in body


def test_other_months_link_back_to_this_month(full: FlaskClient) -> None:
    body = text(full.get("/budgets?month=2025-03"))
    assert "<h2>March 2025</h2>" in body
    assert '<a href="/budgets">This month</a>' in body


def test_last_possible_month_has_no_next_link(client: FlaskClient) -> None:
    body = text(client.get("/budgets?month=9999-12"))
    assert 'rel="prev"' in body
    assert 'rel="next"' not in body


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("month=2026-13", "Not a real month: 2026-13."),
        ("month=december", "Month must be in YYYY-MM format"),
        ("colour=red", "Unknown query parameters: colour."),
    ],
)
def test_unreadable_month_shows_an_error(full, query: str, message: str) -> None:
    response = full.get(f"/budgets?{query}")
    body = text(response)
    assert response.status_code == 400
    assert '<div class="banner banner-error" role="alert">' in body
    assert message in body
    assert "<h3>" not in body
    assert '<a href="/budgets">go to this month</a>' in body


def test_unreadable_month_keeps_what_was_typed(client: FlaskClient) -> None:
    body = text(client.get("/budgets?month=2026-13"))
    assert 'id="month" name="month" value="2026-13"' in body


def test_history_lists_every_change_with_stops(client, database) -> None:
    budgets = service(database)
    budgets.set_budget("Food", Decimal("300.00"), Month(2027, 1))
    budgets.set_budget("Food", Decimal("350.00"), Month(2027, 3))
    budgets.stop_budget("Food", Month(2027, 6))
    body = text(client.get("/budgets"))
    rows = re.findall(
        r"<tr>\s*<td>([^<]+)</td>\s*<td>([^<]+)</td>\s*"
        r'<td class="amount">([^<]+)</td>',
        body,
    )
    assert rows == [
        ("January 2027", "Food", "$300.00"),
        ("March 2027", "Food", "$350.00"),
        ("June 2027", "Food", "Stopped"),
    ]


def test_budget_page_escapes_user_text(client, database) -> None:
    service(database).set_budget("<b>Fun</b>", Decimal("10.00"), DECEMBER)
    body = text(client.get("/budgets"))
    assert "<b>Fun" not in body
    assert "<h3>&lt;b&gt;Fun&lt;/b&gt;</h3>" in body


# Setting a budget -------------------------------------------------------------


def test_set_form_is_labelled_and_starts_with_this_month(client) -> None:
    response = client.get("/budgets/set")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Set a budget - PennyTrack</title>" in body
    for name in ("budget", "amount", "month"):
        assert f'<label class="label" for="{name}">' in body
    assert 'type="month" id="month" name="month" value="2026-12"' in body
    assert '<option value="overall">Overall monthly budget (all spending)</option>' in (
        body
    )
    assert '<option value="category:Food">Food</option>' in body


def test_edit_link_fills_in_the_budget_and_its_amount(full: FlaskClient) -> None:
    body = text(full.get("/budgets/set?budget=category:food&month=2026-12"))
    assert '<option value="category:Food" selected>Food</option>' in body
    assert 'id="amount" name="amount" value="500.00"' in body


def test_add_link_for_a_month_without_that_budget_leaves_amount_empty(full) -> None:
    body = text(full.get("/budgets/set?budget=overall&month=2026-11"))
    assert '<option value="overall" selected>' in body
    assert 'id="amount" name="amount" value=""' in body
    assert 'value="2026-11"' in body


def test_setting_stores_the_change_and_shows_that_month(client, database) -> None:
    response = client.post("/budgets/set", data=VALID)
    assert response.status_code == 302
    assert response.headers["Location"] == "/budgets?month=2027-01"
    assert changes(database) == [("Food", "2027-01", Decimal("250.00"))]


def test_after_setting_the_page_says_so_once(client: FlaskClient) -> None:
    body = text(client.post("/budgets/set", data=VALID, follow_redirects=True))
    assert '<div class="banner banner-success" role="status">' in body
    assert "The Food budget is set to $250.00 from January 2027." in body
    assert "$250.00 from January 2027" not in text(client.get("/budgets"))


def test_setting_the_overall_budget(client, database) -> None:
    data = {**VALID, "budget": "overall", "amount": "1234.5"}
    body = text(client.post("/budgets/set", data=data, follow_redirects=True))
    assert "The overall budget is set to $1,234.50 from January 2027." in body
    assert changes(database) == [(None, "2027-01", Decimal("1234.50"))]


def test_category_is_matched_ignoring_case(client, database) -> None:
    client.post("/budgets/set", data={**VALID, "budget": "category:FOOD"})
    assert changes(database)[0][0] == "Food"


def test_a_new_amount_leaves_earlier_months_alone(full, database) -> None:
    data = {"budget": "category:Food", "amount": "600.00", "month": "2027-02"}
    full.post("/budgets/set", data=data)
    assert "$412.50 of $500.00 (82%)" in text(full.get("/budgets?month=2026-12"))
    assert "$0.00 of $600.00 (0%), $600.00 left" in text(
        full.get("/budgets?month=2027-02")
    )


def test_empty_set_form_lists_every_problem(client, database) -> None:
    response = client.post("/budgets/set", data=dict.fromkeys(VALID, ""))
    body = text(response)
    assert response.status_code == 400
    assert "<title>Error: Set a budget - PennyTrack</title>" in body
    for field, message in (
        ("budget", "Choose a budget."),
        ("amount", "Enter an amount."),
        ("month", "Enter a month."),
    ):
        assert f'<a href="#{field}">{message}</a>' in body
        assert f'id="{field}-error"' in body
    assert changes(database) == []


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("amount", "12.345", "Amount cannot have more than 2 decimal places."),
        ("amount", "0", "Amount must be greater than zero."),
        ("amount", "$40", "Invalid amount: &#39;$40&#39;."),
        ("month", "2026-13", "Not a real month: 2026-13."),
        ("month", "12/2026", "Month must be in YYYY-MM format"),
        ("budget", "category:Rockets", "Choose a category from the list."),
        ("budget", "Food", "Choose a budget from the list."),
    ],
)
def test_invalid_field_is_explained_and_kept(
    client, database, field: str, value: str, message: str
) -> None:
    response = client.post("/budgets/set", data={**VALID, field: value})
    body = text(response)
    assert response.status_code == 400
    assert message in body
    assert 'aria-invalid="true"' in body
    assert changes(database) == []


def test_form_keeps_and_escapes_what_was_typed(client: FlaskClient) -> None:
    data = {**VALID, "amount": '"><script>x</script>'}
    body = text(client.post("/budgets/set", data=data))
    assert "<script>x" not in body
    assert 'value="&#34;&gt;&lt;script&gt;x&lt;/script&gt;"' in body
    assert '<option value="category:Food" selected>Food</option>' in body


def test_a_budget_set_elsewhere_can_be_chosen(client, database) -> None:
    # A budget set through the API may name a category nobody has used yet.
    service(database).set_budget("Pottery classes", Decimal("80.00"), DECEMBER)
    body = text(client.get("/budgets/set"))
    assert '<option value="category:Pottery classes">' in body


# Stopping a budget -----------------------------------------------------------


def test_stop_page_shows_the_budget_and_changes_nothing(full, database) -> None:
    before = changes(database)
    body = text(full.get("/budgets/stop?budget=category:Food&month=2026-12"))
    assert "<h1>Stop a budget</h1>" in body
    assert '<option value="category:Food" selected>Food</option>' in body
    assert 'id="amount"' not in body
    assert (
        '<button class="button button-primary" type="submit">Stop budget</button>'
        in (body)
    )
    assert changes(database) == before


def test_stopping_ends_the_budget_from_that_month(full, database) -> None:
    data = {"budget": "category:Food", "month": "2027-01"}
    response = full.post("/budgets/stop", data=data)
    assert response.status_code == 302
    assert response.headers["Location"] == "/budgets?month=2027-01"
    assert ("Food", "2027-01", None) in changes(database)
    page = text(full.get("/budgets?month=2027-01"))
    assert "The Food budget is stopped from January 2027." in page
    assert "<h3>Food</h3>" not in page
    assert "<h3>Food</h3>" in text(full.get("/budgets?month=2026-12"))


def test_stopping_a_budget_that_is_not_running_is_refused(client, database) -> None:
    response = client.post(
        "/budgets/stop", data={"budget": "category:Food", "month": "2026-12"}
    )
    body = text(response)
    assert response.status_code == 400
    assert "budget in 2026-12 to stop." in body
    assert '<a href="#month">' in body
    assert changes(database) == []


def test_empty_stop_form_lists_both_problems(client: FlaskClient) -> None:
    response = client.post("/budgets/stop", data={"budget": "", "month": ""})
    body = text(response)
    assert response.status_code == 400
    assert '<a href="#budget">Choose a budget.</a>' in body
    assert '<a href="#month">Enter a month.</a>' in body


# CSRF and safety ----------------------------------------------------------------


def csrf_token(body: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize("path", ["/budgets/set", "/budgets/stop"])
def test_changes_without_the_token_are_refused(database: Path, path: str) -> None:
    seed(database, EXPENSES)
    set_budgets(database)
    before = changes(database)
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = client.post(path, data={**VALID, "month": "2026-12"})
    assert response.status_code == 400
    assert "reload the page" in text(response)
    assert changes(database) == before


def test_set_form_carries_a_working_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    token = csrf_token(text(client.get("/budgets/set")))
    response = client.post("/budgets/set", data={**VALID, "csrf_token": token})
    assert response.status_code == 302
    assert len(changes(database)) == 1


def test_get_requests_never_change_budgets(full, database) -> None:
    before = changes(database)
    for path in (
        "/budgets",
        "/budgets?month=2027-01",
        "/budgets/set?budget=category:Food&month=2026-12",
        "/budgets/stop?budget=category:Food&month=2026-12",
    ):
        assert full.get(path).status_code == 200
    assert changes(database) == before


def test_every_address_in_the_budget_pages_is_local(full: FlaskClient) -> None:
    for path in ("/budgets", "/budgets/set", "/budgets/stop"):
        body = text(full.get(path))
        for marker in ('href="', 'src="', 'action="'):
            for part in body.split(marker)[1:]:
                assert part.startswith(("/", "#")), part[:40]
