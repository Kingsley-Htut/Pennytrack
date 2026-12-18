"""Tests for the expense pages: list, add, edit and delete (Step 22)."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

import pennytrack
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

TODAY = date(2026, 12, 17)
STATIC = Path(pennytrack.__file__).parent / "static"
SAMPLE = (
    ("2026-11-03", "12.50", "Food", "Lunch at work"),
    ("2026-11-20", "80.00", "Transport", "Train pass"),
    ("2026-12-01", "4.50", "Food", "Coffee beans"),
    ("2026-12-10", "1234.50", "Shopping", "New laptop stand"),
)
VALID = {
    "date": "2026-12-15",
    "amount": "45.90",
    "category": "Food",
    "description": "Weekly groceries",
}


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


def stored(database: Path) -> list[tuple[str, str, Decimal, str, str]]:
    """Return what the database holds, as plain tuples."""
    return [
        (e.id, e.date.isoformat(), e.amount, e.category, e.description)
        for e in SqliteExpenseRepository(database).list_all()
    ]


def text(response) -> str:
    return response.get_data(as_text=True)


def row_ids(body: str) -> list[str]:
    """Return the expense IDs in table order."""
    return re.findall(r'<th scope="row" class="nowrap">(EXP-[0-9]+)</th>', body)


# The list ----------------------------------------------------------------


def test_empty_list_invites_the_first_expense(client: FlaskClient) -> None:
    response = client.get("/expenses")
    body = text(response)
    assert response.status_code == 200
    assert "No expenses yet. Add your first expense to get started." in body
    assert '<a class="button button-primary" href="/expenses/new">' in body
    assert "<table" not in body


def test_list_shows_newest_first_by_default(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses"))
    assert row_ids(body) == ["EXP-0004", "EXP-0003", "EXP-0002", "EXP-0001"]
    assert "<caption>Expenses, sorted by date, newest first</caption>" in body


def test_list_shows_amounts_with_two_places_and_separators(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses"))
    assert '<td class="amount">$1,234.50</td>' in body
    assert '<td class="amount">$4.50</td>' in body


def test_list_rows_have_named_edit_and_delete_links(client, database) -> None:
    seed(database, SAMPLE[:1])
    body = text(client.get("/expenses"))
    assert '<a href="/expenses/EXP-0001/edit">Edit EXP-0001</a>' in body
    assert '<a href="/expenses/EXP-0001/delete">Delete EXP-0001</a>' in body


def test_search_matches_description_ignoring_case(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses?q=COFFEE"))
    assert row_ids(body) == ["EXP-0003"]
    assert 'value="COFFEE"' in body


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("category=Food", ["EXP-0003", "EXP-0001"]),
        ("start=2026-11-15&end=2026-12-05", ["EXP-0003", "EXP-0002"]),
        ("min=10&max=100", ["EXP-0002", "EXP-0001"]),
        ("sort=amount&order=asc", ["EXP-0003", "EXP-0001", "EXP-0002", "EXP-0004"]),
        ("sort=date&order=asc", ["EXP-0001", "EXP-0002", "EXP-0003", "EXP-0004"]),
    ],
)
def test_filters_and_sorting(client, database, query: str, expected) -> None:
    seed(database, SAMPLE)
    response = client.get(f"/expenses?{query}")
    assert response.status_code == 200
    assert row_ids(text(response)) == expected


def test_equal_dates_are_ordered_by_id(client, database) -> None:
    seed(
        database,
        [("2026-12-01", "1.00", "Food", "A"), ("2026-12-01", "2.00", "Food", "B")],
    )
    assert row_ids(text(client.get("/expenses"))) == ["EXP-0001", "EXP-0002"]


def test_filter_form_keeps_the_chosen_values(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses?category=Food&sort=amount&order=asc"))
    assert '<option value="Food" selected>Food</option>' in body
    assert '<option value="amount" selected>Amount</option>' in body
    assert '<option value="asc" selected>Oldest or lowest first</option>' in body


def test_sorted_column_has_aria_sort_and_a_reversing_link(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses"))
    assert '<th scope="col" aria-sort="descending">' in body
    assert 'href="/expenses?sort=date&amp;order=asc">Date</a>' in body
    assert 'href="/expenses?sort=amount&amp;order=desc">Amount</a>' in body


def test_no_match_offers_to_clear_the_filters(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses?q=nothing-like-this"))
    assert "No expenses match these filters." in body
    assert 'href="/expenses">Clear filters</a>' in body


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("min=abc", "Query parameter &#39;min&#39;: Invalid amount"),
        ("min=50&max=10", "The minimum amount cannot exceed the maximum."),
        ("start=2026-12-31&end=2026-01-01", "The start date cannot be after"),
        ("start=2026-02-30", "Not a real calendar date"),
        ("order=sideways", "must be asc or desc"),
        ("page=0", "must be a whole number of 1 or more"),
        ("colour=red", "Unknown query parameters: colour."),
    ],
)
def test_unreadable_filters_show_an_error(client, database, query, message) -> None:
    seed(database, SAMPLE)
    response = client.get(f"/expenses?{query}")
    body = text(response)
    assert response.status_code == 400
    assert '<div class="banner banner-error" role="alert">' in body
    assert message in body
    assert "<table" not in body


def test_unreadable_filter_keeps_what_was_typed(client: FlaskClient) -> None:
    body = text(client.get("/expenses?min=abc"))
    assert 'id="min" name="min" value="abc"' in body


def test_list_escapes_user_text(client, database) -> None:
    seed(database, [("2026-12-01", "1.00", "Food", "<script>alert(1)</script>")])
    body = text(client.get("/expenses"))
    assert "<script>alert" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


def thirty_expenses() -> list[tuple[str, str, str, str]]:
    return [
        (f"2026-11-{day:02d}", "1.00", "Food", f"Item {day}") for day in range(1, 31)
    ]


def test_first_page_shows_25_rows_and_a_next_link(client, database) -> None:
    seed(database, thirty_expenses())
    body = text(client.get("/expenses"))
    assert len(row_ids(body)) == 25
    assert "Showing 1 to 25 of 30" in body
    assert 'href="/expenses?sort=date&amp;order=desc&amp;page=2" rel="next"' in body
    assert 'rel="prev"' not in body


def test_last_page_shows_the_rest_and_a_previous_link(client, database) -> None:
    seed(database, thirty_expenses())
    body = text(client.get("/expenses?page=2"))
    assert row_ids(body) == ["EXP-0005", "EXP-0004", "EXP-0003", "EXP-0002", "EXP-0001"]
    assert "Showing 26 to 30 of 30" in body
    assert 'page=1" rel="prev"' in body
    assert 'rel="next"' not in body


def test_paging_keeps_the_filters(client, database) -> None:
    seed(database, thirty_expenses())
    body = text(client.get("/expenses?category=Food"))
    assert "category=Food&amp;page=2" in body


def test_page_past_the_end_links_to_the_first_page(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses?page=3"))
    assert "There is no page 3 for this list." in body
    assert 'href="/expenses?sort=date&amp;order=desc">Go to the first page</a>' in body


# Adding --------------------------------------------------------------------


def test_add_form_is_labelled_and_starts_with_today(client: FlaskClient) -> None:
    response = client.get("/expenses/new")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Add expense - PennyTrack</title>" in body
    for name in ("date", "amount", "category", "description"):
        assert f'<label class="label" for="{name}">' in body
    assert 'type="date" id="date" name="date" value="2026-12-17"' in body
    assert 'type="text" inputmode="decimal" id="amount"' in body
    assert 'aria-describedby="amount-hint"' in body
    assert '<option value="Food">Food</option>' in body


def test_adding_stores_the_expense_and_redirects(client, database) -> None:
    response = client.post("/expenses/new", data=VALID)
    assert response.status_code == 302
    assert response.headers["Location"] == "/expenses"
    assert stored(database) == [
        ("EXP-0001", "2026-12-15", Decimal("45.90"), "Food", "Weekly groceries")
    ]


def test_after_adding_the_list_says_so_once(client: FlaskClient) -> None:
    body = text(client.post("/expenses/new", data=VALID, follow_redirects=True))
    assert '<div class="banner banner-success" role="status">' in body
    assert "Expense EXP-0001 added." in body
    assert "Expense EXP-0001 added." not in text(client.get("/expenses"))


def test_amount_is_kept_exactly(client, database) -> None:
    client.post("/expenses/new", data={**VALID, "amount": "0.10"})
    assert stored(database)[0][2] == Decimal("0.10")


def test_category_is_matched_ignoring_case(client, database) -> None:
    client.post("/expenses/new", data={**VALID, "category": "food"})
    assert stored(database)[0][3] == "Food"


def test_empty_form_lists_every_problem(client, database) -> None:
    blank = dict.fromkeys(VALID, "")
    response = client.post("/expenses/new", data=blank)
    body = text(response)
    assert response.status_code == 400
    assert "<title>Error: Add expense - PennyTrack</title>" in body
    assert "There is a problem" in body
    for field, message in (
        ("date", "Enter a date."),
        ("amount", "Enter an amount."),
        ("category", "Choose a category."),
        ("description", "Enter a description."),
    ):
        assert f'<a href="#{field}">{message}</a>' in body
        assert f'id="{field}-error"' in body
    assert stored(database) == []


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("amount", "12.345", "Amount cannot have more than 2 decimal places."),
        ("amount", "-5", "Amount must be greater than zero."),
        ("amount", "abc", "Invalid amount: &#39;abc&#39;."),
        ("date", "2026-02-30", "Not a real calendar date"),
        ("date", "17/12/2026", "Date must be in YYYY-MM-DD format"),
        ("category", "Rockets", "Choose a category from the list."),
    ],
)
def test_invalid_field_is_explained_and_kept(
    client, database, field: str, value: str, message: str
) -> None:
    response = client.post("/expenses/new", data={**VALID, field: value})
    body = text(response)
    assert response.status_code == 400
    assert message in body
    assert 'aria-invalid="true"' in body
    assert 'value="Weekly groceries"' in body
    assert stored(database) == []


def test_form_escapes_what_was_typed(client: FlaskClient) -> None:
    data = {**VALID, "amount": "", "description": '"><script>x</script>'}
    body = text(client.post("/expenses/new", data=data))
    assert "<script>x" not in body
    assert "&#34;&gt;&lt;script&gt;x&lt;/script&gt;" in body


# Editing -------------------------------------------------------------------


def test_edit_form_is_filled_in(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses/EXP-0004/edit"))
    assert "<h1>Edit EXP-0004</h1>" in body
    assert 'value="2026-12-10"' in body
    assert 'value="1234.50"' in body
    assert '<option value="Shopping" selected>Shopping</option>' in body
    assert 'value="New laptop stand"' in body


def test_editing_saves_and_keeps_the_id(client, database) -> None:
    seed(database, SAMPLE[:2])
    response = client.post("/expenses/EXP-0002/edit", data=VALID)
    assert response.status_code == 302
    rows = stored(database)
    assert rows[1] == (
        "EXP-0002",
        "2026-12-15",
        Decimal("45.90"),
        "Food",
        "Weekly groceries",
    )
    assert rows[0][0] == "EXP-0001"
    body = text(client.get("/expenses"))
    assert "Expense EXP-0002 updated." in body


def test_invalid_edit_changes_nothing(client, database) -> None:
    seed(database, SAMPLE[:1])
    before = stored(database)
    response = client.post("/expenses/EXP-0001/edit", data={**VALID, "amount": "0"})
    assert response.status_code == 400
    assert "Amount must be greater than zero." in text(response)
    assert stored(database) == before


@pytest.mark.parametrize("action", ["edit", "delete"])
def test_unknown_expense_gives_404(client, database, action: str) -> None:
    seed(database, SAMPLE[:1])
    response = client.get(f"/expenses/EXP-0099/{action}")
    assert response.status_code == 404
    assert "<title>Expense not found (404) - PennyTrack</title>" in text(response)


def test_malformed_id_gives_400(client: FlaskClient) -> None:
    response = client.get("/expenses/banana/edit")
    assert response.status_code == 400
    assert "ID must look like EXP-0001" in text(response)


# Deleting ------------------------------------------------------------------


def test_delete_page_shows_the_expense_and_deletes_nothing(client, database) -> None:
    seed(database, SAMPLE)
    body = text(client.get("/expenses/EXP-0004/delete"))
    assert "<h1>Delete EXP-0004</h1>" in body
    assert "<dd>$1,234.50</dd>" in body
    assert "<dd>New laptop stand</dd>" in body
    assert (
        '<button class="button button-danger" type="submit">Delete expense</button>'
        in body
    )
    assert len(stored(database)) == 4


def test_confirming_deletes_and_says_so(client, database) -> None:
    seed(database, SAMPLE)
    response = client.post("/expenses/EXP-0002/delete")
    assert response.status_code == 302
    assert [row[0] for row in stored(database)] == ["EXP-0001", "EXP-0003", "EXP-0004"]
    assert "Expense EXP-0002 deleted." in text(client.get("/expenses"))
    assert client.get("/expenses/EXP-0002/delete").status_code == 404


# CSRF ----------------------------------------------------------------------


def csrf_token(body: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize("path", ["/expenses/new", "/expenses/EXP-0001/delete"])
def test_changes_without_the_token_are_refused(database: Path, path: str) -> None:
    seed(database, SAMPLE[:1])
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = client.post(path, data=VALID)
    assert response.status_code == 400
    assert "reload the page" in text(response)
    assert len(stored(database)) == 1


def test_forms_carry_a_working_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    token = csrf_token(text(client.get("/expenses/new")))
    response = client.post("/expenses/new", data={**VALID, "csrf_token": token})
    assert response.status_code == 302
    assert len(stored(database)) == 1


def test_get_requests_never_change_data(client, database) -> None:
    seed(database, SAMPLE)
    for path in ("/expenses", "/expenses/EXP-0001/edit", "/expenses/EXP-0001/delete"):
        client.get(path)
    assert len(stored(database)) == 4


def test_ids_dates_and_amounts_stay_on_one_line(client, database) -> None:
    seed(database, SAMPLE[:1])
    body = text(client.get("/expenses"))
    assert '<th scope="row" class="nowrap">EXP-0001</th>' in body
    assert '<td class="nowrap">2026-11-03</td>' in body
    css = (STATIC / "css" / "components.css").read_text(encoding="utf-8")
    for rule in (".table .amount {", ".table .nowrap {"):
        block = css.split(rule, 1)[1].split("}", 1)[0]
        assert "white-space: nowrap;" in block
