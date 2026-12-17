"""Tests for the Settings page, the settings API and the symbol on every page.

Step 25c, FR-21, ADR 0018.
"""

import io
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pennytrack import __version__
from pennytrack.budget_service import BudgetService
from pennytrack.budgets import Month
from pennytrack.models import NewExpense
from pennytrack.settings_service import CURRENCY_SYMBOL
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

TODAY = date(2026, 12, 17)
EXPENSES = (
    ("2026-11-20", "100.00", "Food", "Last month"),
    ("2026-12-01", "1234.50", "Shopping", "Laptop stand"),
    ("2026-12-05", "12.00", "Food", "Lunch"),
)
EURO = "\u20ac"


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


def symbol(database: Path) -> str | None:
    return SqliteExpenseRepository(database).get_setting(CURRENCY_SYMBOL)


def use_symbol(database: Path, value: str) -> None:
    SqliteExpenseRepository(database).save_setting(CURRENCY_SYMBOL, value)


def text(response) -> str:
    return response.get_data(as_text=True)


def change(client: FlaskClient, value: str, **fields: str):
    return client.post("/settings", data={"currency_symbol": value, **fields})


def csrf_token(body: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


def token_headers(client: FlaskClient) -> dict[str, str]:
    token = client.get("/api/csrf-token").get_json()["csrf_token"]
    return {"X-CSRFToken": token}


def patch(client: FlaskClient, body: Any):
    return client.patch("/api/settings", json=body, headers=token_headers(client))


# The page -------------------------------------------------------------------


def test_settings_is_the_last_link_in_the_navigation(client: FlaskClient) -> None:
    body = text(client.get("/expenses"))
    assert body.count('<a href="/settings">Settings</a>') == 2
    imports = body.index('<a href="/import-export">Import / Export</a>')
    assert imports < body.index('<a href="/settings">Settings</a>')
    page = text(client.get("/settings"))
    assert page.count('<a href="/settings" aria-current="page">Settings</a>') == 2


def test_page_shows_the_symbol_an_example_and_where_the_data_is(
    client: FlaskClient, database: Path
) -> None:
    response = client.get("/settings")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Settings - PennyTrack</title>" in body
    assert body.count("<h1>") == 1
    assert 'id="currency_symbol" name="currency_symbol" value="$"' in body
    assert '<strong class="setting-example">$1,234.50</strong>' in body
    assert f"<dd>{database.parent}</dd>" in body
    assert f"<dd>{database}</dd>" in body
    assert f"<dd>{__version__}</dd>" in body
    assert "Amounts are never converted" in body


def test_changing_the_symbol_stores_it_and_says_so(
    client: FlaskClient, database: Path
) -> None:
    response = change(client, " AUD ")
    assert response.status_code == 302
    assert response.headers["Location"] == "/settings"
    assert symbol(database) == "AUD"
    body = text(client.get("/settings"))
    assert "Amounts are now shown with AUD, for example AUD 1,234.50." in body
    assert 'name="currency_symbol" value="AUD"' in body
    assert "Amounts are now shown" not in text(client.get("/settings"))


def test_an_empty_symbol_is_refused(client: FlaskClient, database: Path) -> None:
    response = change(client, "   ")
    body = text(response)
    assert response.status_code == 400
    assert "<title>Error: Settings - PennyTrack</title>" in body
    assert '<a href="#currency_symbol">Enter a currency symbol.</a>' in body
    assert 'aria-invalid="true"' in body
    assert symbol(database) == "$"


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("DOLLAR", "at most 5 characters"),
        ("5$", "cannot contain digits"),
        ("A B", "cannot contain spaces"),
    ],
)
def test_an_invalid_symbol_is_explained_and_kept(
    client: FlaskClient, database: Path, value: str, message: str
) -> None:
    response = change(client, value)
    body = text(response)
    assert response.status_code == 400
    assert message in body
    assert f'name="currency_symbol" value="{value}"' in body
    assert symbol(database) == "$"


def test_a_symbol_is_escaped_wherever_it_is_shown(
    client: FlaskClient, database: Path
) -> None:
    seed(database, EXPENSES)
    assert change(client, "<b>").status_code == 302
    for path in ("/settings", "/expenses", "/reports", "/"):
        body = text(client.get(path))
        assert "<b>" not in body
        assert "&lt;b&gt;" in body


# The symbol on every page -------------------------------------------------------


def test_every_page_shows_amounts_with_the_symbol(
    client: FlaskClient, database: Path
) -> None:
    seed(database, EXPENSES)
    store = SqliteExpenseRepository(database)
    BudgetService(store, store).set_budget("Food", Decimal("100.00"), Month(2026, 12))
    use_symbol(database, EURO)
    pages = {
        "/expenses": f'<td class="amount">{EURO}1,234.50</td>',
        "/expenses/EXP-0002/delete": f"<dd>{EURO}1,234.50</dd>",
        "/reports": f'<p class="card-figure">{EURO}1,346.50</p>',
        "/budgets": f"{EURO}12.00 of {EURO}100.00 (12%), {EURO}88.00 left",
        "/": f"Shopping was the largest category in December 2026: {EURO}1,234.50",
    }
    for path, expected in pages.items():
        assert expected in text(client.get(path)), path
    history = text(client.get("/budgets"))
    assert f'<td class="amount">{EURO}100.00</td>' in history


def test_banners_and_the_import_preview_use_the_symbol(
    client: FlaskClient, database: Path
) -> None:
    use_symbol(database, EURO)
    data = {"budget": "category:Food", "amount": "250.00", "month": "2027-01"}
    body = text(client.post("/budgets/set", data=data, follow_redirects=True))
    assert f"The Food budget is set to {EURO}250.00 from January 2027." in body
    csv = b"date,amount,category,description\r\n2026-12-03,12.00,Food,Lunch\r\n"
    upload = {"file": (io.BytesIO(csv), "expenses.csv")}
    preview = text(client.post("/import-export/preview", data=upload))
    assert f'<td class="amount">{EURO}12.00</td>' in preview


def test_a_symbol_with_letters_gets_a_space_and_minus_comes_first(
    client: FlaskClient, database: Path
) -> None:
    seed(
        database,
        [("2026-11-20", "100.00", "Food", "x"), ("2026-12-01", "40.00", "Food", "y")],
    )
    use_symbol(database, "AUD")
    body = text(client.get("/"))
    assert "December 2026: AUD 40.00 spent, AUD 60.00 less than in November 2026." in (
        body
    )
    assert '<td class="amount">-AUD 60.00</td>' in body


def test_typed_fields_csv_and_the_api_keep_plain_numbers(
    client: FlaskClient, database: Path
) -> None:
    seed(database, EXPENSES)
    use_symbol(database, EURO)
    assert 'value="1234.50"' in text(client.get("/expenses/EXP-0002/edit"))
    assert EURO.encode() not in client.get("/api/export").data
    assert b"1234.50" in client.get("/api/export").data
    amounts = [e["amount"] for e in client.get("/api/expenses").get_json()["expenses"]]
    assert "1234.50" in amounts


# The API ------------------------------------------------------------------------


def test_api_returns_the_settings(client: FlaskClient, database: Path) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert response.get_json() == {
        "currency_symbol": "$",
        "database": str(database),
        "version": __version__,
    }


def test_api_changes_the_symbol(client: FlaskClient, database: Path) -> None:
    response = patch(client, {"currency_symbol": " \u00a3 "})
    assert response.status_code == 200
    assert response.get_json()["currency_symbol"] == "\u00a3"
    assert symbol(database) == "\u00a3"
    assert '<strong class="setting-example">\u00a31,234.50</strong>' in text(
        client.get("/settings")
    )


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({}, "Missing fields: currency_symbol."),
        ({"currency_symbol": None}, "These fields cannot be null: currency_symbol."),
        ({"currency_symbol": 5}, "Currency symbol must be text, not int."),
        ({"currency_symbol": "12"}, "Currency symbol cannot contain digits."),
        ({"currency_symbol": "$", "version": "2"}, "Unknown fields: version."),
        (["$"], "The request body must be a JSON object"),
    ],
)
def test_api_refuses_bad_settings(
    client: FlaskClient, database: Path, body: Any, message: str
) -> None:
    response = patch(client, body)
    assert response.status_code == 400
    assert message in response.get_json()["error"]["message"]
    assert symbol(database) == "$"


def test_api_change_needs_the_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = client.patch("/api/settings", json={"currency_symbol": "AUD"})
    assert response.status_code == 400
    assert symbol(database) == "$"


# Safety -------------------------------------------------------------------------


def test_changes_without_the_token_are_refused(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = change(client, "AUD")
    assert response.status_code == 400
    assert "This form has expired" in text(response)
    assert symbol(database) == "$"


def test_the_form_carries_a_working_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    token = csrf_token(text(client.get("/settings")))
    assert change(client, "AUD", csrf_token=token).status_code == 302
    assert symbol(database) == "AUD"


def test_get_requests_never_change_settings(
    client: FlaskClient, database: Path
) -> None:
    client.get("/settings?currency_symbol=AUD")
    client.get("/api/settings")
    assert symbol(database) == "$"


def test_every_address_in_the_page_is_local(client: FlaskClient) -> None:
    body = text(client.get("/settings"))
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]
