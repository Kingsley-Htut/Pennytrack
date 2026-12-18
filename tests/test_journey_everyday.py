"""Journey: everyday use of the pages with real security settings.

A person adds a category and an expense, edits it, changes the currency
symbol and deletes the expense, all through the forms with CSRF protection
on, as in "pennytrack serve" (NFR-03, ADR 0013, ADR 0018). Changes sent
without a valid token are refused and change nothing. All data is synthetic.
"""

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from helpers import (
    browser,
    build_app,
    follow,
    form_token,
    seed,
    stored,
    submit,
    text,
)

from pennytrack.web.errors import EXPIRED_FORM_MESSAGE

COFFEE = ("2026-12-01", "4.50", "Food", "Coffee")
VALID = {
    "date": "2026-12-15",
    "amount": "45.90",
    "category": "Food",
    "description": "Weekly groceries",
}


def upload() -> dict[str, Any]:
    return {"file": (io.BytesIO(b"date,amount,category,description\r\n"), "a.csv")}


def state(client: FlaskClient) -> tuple[Any, ...]:
    """Everything a form could change, read through the API."""
    return (
        client.get("/api/expenses").get_json(),
        client.get("/api/categories").get_json(),
        client.get("/api/budgets/changes").get_json(),
        client.get("/api/settings").get_json()["currency_symbol"],
    )


def test_a_day_of_use_through_the_pages(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    client = browser(database)
    assert "No expenses yet." in text(client.get("/expenses"))

    page = follow(client, submit(client, "/categories", {"name": "Gifts"}))
    assert "The category Gifts was added." in page

    present = {**VALID, "category": "gifts", "description": "Birthday present"}
    page = follow(client, submit(client, "/expenses/new", present))
    assert "Expense EXP-0001 added." in page
    assert stored(database) == [
        ("EXP-0001", "2026-12-15", "45.90", "Gifts", "Birthday present")
    ]

    edited = {**present, "amount": "49.90"}
    page = follow(client, submit(client, "/expenses/EXP-0001/edit", edited))
    assert "Expense EXP-0001 updated." in page
    assert stored(database)[0][2] == "49.90"

    page = follow(client, submit(client, "/settings", {"currency_symbol": " AUD "}))
    assert "Amounts are now shown with AUD, for example AUD 1,234.50." in page
    for url in ("/expenses", "/", "/reports"):
        assert "AUD 49.90" in text(client.get(url)), url
    # The symbol is for the pages only: the API and CSV files keep plain numbers.
    assert client.get("/api/expenses/EXP-0001").get_json()["amount"] == "49.90"
    exported = client.get("/api/export").get_data(as_text=True)
    assert ",49.90," in exported
    assert "AUD" not in exported

    categories = text(client.get("/categories"))
    assert "Gifts" in categories
    assert "Custom" in categories

    confirm = client.get("/expenses/EXP-0001/delete")
    assert "Delete expense" in text(confirm)
    assert len(stored(database)) == 1
    page = follow(client, submit(client, "/expenses/EXP-0001/delete", {}))
    assert "Expense EXP-0001 deleted." in page
    assert stored(database) == []
    assert "No expenses yet." in text(client.get("/expenses"))


FORMS: list[tuple[str, Callable[[], dict[str, Any]]]] = [
    ("/expenses/new", lambda: dict(VALID)),
    ("/expenses/EXP-0001/edit", lambda: {**VALID, "amount": "99.00"}),
    ("/expenses/EXP-0001/delete", dict),
    ("/categories", lambda: {"name": "Pets"}),
    (
        "/budgets/set",
        lambda: {"budget": "overall", "amount": "100.00", "month": "2026-12"},
    ),
    ("/settings", lambda: {"currency_symbol": "EUR"}),
    ("/import-export/preview", upload),
    ("/import-export/import", lambda: {"draft": "x", "include_duplicates": "false"}),
]


@pytest.mark.parametrize(("url", "fields"), FORMS, ids=[url for url, _ in FORMS])
def test_a_form_without_a_valid_token_is_refused(
    tmp_path: Path, url: str, fields: Callable[[], dict[str, Any]]
) -> None:
    database = tmp_path / "test.db"
    seed(database, [COFFEE])
    client = browser(database)
    before = state(client)
    other_browser = browser(database)
    stolen = form_token(text(other_browser.get("/expenses/new")))
    client.get("/expenses/new")

    for token in (None, "not-a-real-token", stolen):
        data = fields() if token is None else {**fields(), "csrf_token": token}
        response = client.post(url, data=data)
        assert response.status_code == 400, token
        assert "Please reload the page and try again." in text(response)
    assert state(client) == before


API_CHANGES = [
    ("post", "/api/expenses", VALID),
    ("patch", "/api/expenses/EXP-0001", {"amount": "99.00"}),
    ("delete", "/api/expenses/EXP-0001", None),
    ("post", "/api/categories", {"name": "Pets"}),
    ("patch", "/api/settings", {"currency_symbol": "EUR"}),
    ("post", "/api/budgets", {"category": None, "amount": "100.00"}),
]


@pytest.mark.parametrize(
    ("method", "url", "body"), API_CHANGES, ids=[f"{m} {u}" for m, u, _ in API_CHANGES]
)
def test_an_api_change_without_the_token_header_is_refused(
    tmp_path: Path, method: str, url: str, body: dict[str, Any] | None
) -> None:
    database = tmp_path / "test.db"
    seed(database, [COFFEE])
    client = browser(database)
    before = state(client)
    response = getattr(client, method)(url, json=body)
    assert response.status_code == 400
    assert response.get_json()["error"]["message"] == EXPIRED_FORM_MESSAGE
    assert state(client) == before


def test_a_form_opened_before_a_restart_asks_for_a_reload(tmp_path: Path) -> None:
    database = tmp_path / "test.db"
    first = build_app(database).test_client()
    token = form_token(text(first.get("/expenses/new")))
    cookie = first.get_cookie("session")
    assert cookie is not None

    # "pennytrack serve" was stopped and started again: a new secret key. The
    # browser still holds the page, its token and the old session cookie.
    after_restart = build_app(database).test_client()
    after_restart.set_cookie("session", cookie.value)
    response = after_restart.post("/expenses/new", data={**VALID, "csrf_token": token})
    assert response.status_code == 400
    assert EXPIRED_FORM_MESSAGE in text(response)
    assert stored(database) == []

    # Reloading the page gives a new token, and the form then works.
    page = follow(after_restart, submit(after_restart, "/expenses/new", VALID))
    assert "Expense EXP-0001 added." in page
