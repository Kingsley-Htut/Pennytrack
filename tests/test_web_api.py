"""Tests for the expenses and categories JSON API (FR-22, ADR 0014)."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

VALID = {
    "date": "2026-12-17",
    "amount": "12.50",
    "category": "Food",
    "description": "Lunch",
}
SAMPLE = (
    ("2026-11-03", "12.50", "Food", "Lunch at work"),
    ("2026-11-20", "80.00", "Transport", "Train pass"),
    ("2026-12-01", "4.50", "Food", "Coffee beans"),
    ("2026-12-10", "150.00", "Shopping", "Winter jacket"),
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def client(database: Path) -> FlaskClient:
    return create_app(database, {"TESTING": True}).test_client()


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


def token_headers(client: FlaskClient) -> dict[str, str]:
    token = client.get("/api/csrf-token").get_json()["csrf_token"]
    return {"X-CSRFToken": token}


def ids(response: Any) -> list[str]:
    return [item["id"] for item in response.get_json()["expenses"]]


def error_message(response: Any) -> str:
    return response.get_json()["error"]["message"]


def test_csrf_token_is_given_and_not_cached(client: FlaskClient) -> None:
    response = client.get("/api/csrf-token")
    assert response.status_code == 200
    assert response.get_json()["csrf_token"]
    assert response.headers["Cache-Control"] == "no-store"


def test_changes_without_a_token_are_refused(client: FlaskClient) -> None:
    response = client.post("/api/expenses", json=VALID)
    assert response.status_code == 400
    assert "reload the page" in error_message(response)
    assert client.get("/api/expenses").get_json()["total"] == 0


def test_add_expense_returns_201_with_location(client: FlaskClient) -> None:
    response = client.post("/api/expenses", json=VALID, headers=token_headers(client))
    assert response.status_code == 201
    assert response.headers["Location"] == "/api/expenses/EXP-0001"
    assert response.get_json() == {"id": "EXP-0001", **VALID}


def test_get_expense_by_id(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    response = client.get("/api/expenses/EXP-0003")
    assert response.status_code == 200
    assert response.get_json() == {
        "id": "EXP-0003",
        "date": "2026-12-01",
        "amount": "4.50",
        "category": "Food",
        "description": "Coffee beans",
    }


def test_unknown_id_gives_404(client: FlaskClient) -> None:
    response = client.get("/api/expenses/EXP-0099")
    assert response.status_code == 404
    assert error_message(response) == "No expense with ID EXP-0099."


def test_malformed_id_gives_400(client: FlaskClient) -> None:
    response = client.get("/api/expenses/banana")
    assert response.status_code == 400
    assert "EXP-0001" in error_message(response)


INVALID_BODIES = [
    ({**VALID, "amount": 12.5}, "Amount must be text or Decimal, not float."),
    ({**VALID, "amount": "1.005"}, "more than 2 decimal places"),
    ({**VALID, "date": "17/12/2026"}, "YYYY-MM-DD"),
    ({**VALID, "category": "   "}, "Category cannot be empty."),
    ({**VALID, "description": 7}, "Description must be text, not int."),
    (
        {"date": "2026-12-17", "amount": "1.00"},
        "Missing fields: category, description.",
    ),
    ({**VALID, "notes": "x"}, "Unknown fields: notes."),
    ({**VALID, "category": None}, "These fields cannot be null: category."),
]


@pytest.mark.parametrize(("body", "message"), INVALID_BODIES)
def test_invalid_new_expense_is_refused(
    client: FlaskClient, body: dict[str, Any], message: str
) -> None:
    response = client.post("/api/expenses", json=body, headers=token_headers(client))
    assert response.status_code == 400
    assert message in error_message(response)
    assert client.get("/api/expenses").get_json()["total"] == 0


@pytest.mark.parametrize(
    "send", [{"json": [1, 2]}, {"data": {"date": "2026-12-17"}}], ids=["list", "form"]
)
def test_body_must_be_a_json_object(client: FlaskClient, send: dict[str, Any]) -> None:
    response = client.post("/api/expenses", headers=token_headers(client), **send)
    assert response.status_code == 400
    assert "JSON object" in error_message(response)


def test_amounts_travel_as_exact_strings(client: FlaskClient) -> None:
    body = {**VALID, "amount": "1234.5"}
    response = client.post("/api/expenses", json=body, headers=token_headers(client))
    assert response.get_json()["amount"] == "1234.50"


def test_list_is_paged_25_at_a_time(client: FlaskClient, database: Path) -> None:
    seed(database, [("2026-12-01", "1.00", "Food", f"Item {n}") for n in range(30)])
    first = client.get("/api/expenses").get_json()
    assert len(first["expenses"]) == 25
    assert (first["page"], first["per_page"], first["total"]) == (1, 25, 30)
    assert first["pages"] == 2
    second = client.get("/api/expenses?page=2")
    assert ids(second)[0] == "EXP-0026"
    assert len(ids(second)) == 5
    past_end = client.get("/api/expenses?page=3").get_json()
    assert (past_end["expenses"], past_end["total"]) == ([], 30)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", ["EXP-0001", "EXP-0002", "EXP-0003", "EXP-0004"]),
        ("q=Coffee", ["EXP-0003"]),
        ("category=food", ["EXP-0001", "EXP-0003"]),
        ("start=2026-12-01&end=2026-12-31", ["EXP-0003", "EXP-0004"]),
        ("min=10&max=100", ["EXP-0001", "EXP-0002"]),
        ("sort=amount&order=desc", ["EXP-0004", "EXP-0002", "EXP-0001", "EXP-0003"]),
    ],
)
def test_list_search_filter_and_sort(
    client: FlaskClient, database: Path, query: str, expected: list[str]
) -> None:
    seed(database, SAMPLE)
    response = client.get(f"/api/expenses?{query}")
    assert response.status_code == 200
    assert ids(response) == expected


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("start=2026-12-10&end=2026-12-01", "start date cannot be after"),
        ("start=2026-02-30", "Query parameter 'start'"),
        ("min=abc", "Query parameter 'min'"),
        ("order=sideways", "asc or desc"),
        ("page=0", "Query parameter 'page'"),
        ("page=two", "Query parameter 'page'"),
        ("colour=red", "Unknown query parameters: colour."),
        ("sort=colour", "Sort field must be one of"),
    ],
)
def test_bad_list_parameters_give_400(
    client: FlaskClient, query: str, message: str
) -> None:
    response = client.get(f"/api/expenses?{query}")
    assert response.status_code == 400
    assert message in error_message(response)


def test_empty_list_parameters_are_ignored(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    response = client.get("/api/expenses?q=&category=&page=")
    assert ids(response) == ["EXP-0001", "EXP-0002", "EXP-0003", "EXP-0004"]


def test_patch_changes_only_the_given_fields(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE[:1])
    response = client.patch(
        "/api/expenses/EXP-0001", json={"amount": "9.99"}, headers=token_headers(client)
    )
    assert response.status_code == 200
    assert response.get_json() == {
        "id": "EXP-0001",
        "date": "2026-11-03",
        "amount": "9.99",
        "category": "Food",
        "description": "Lunch at work",
    }
    assert client.get("/api/expenses/EXP-0001").get_json()["amount"] == "9.99"


def test_patch_with_nothing_to_change_gives_400(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE[:1])
    response = client.patch(
        "/api/expenses/EXP-0001", json={}, headers=token_headers(client)
    )
    assert response.status_code == 400
    assert error_message(response) == "Nothing to update."


def test_patch_unknown_id_gives_404(client: FlaskClient) -> None:
    response = client.patch(
        "/api/expenses/EXP-0099", json={"amount": "1.00"}, headers=token_headers(client)
    )
    assert response.status_code == 404


def test_delete_returns_the_expense_then_it_is_gone(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE[:1])
    response = client.delete("/api/expenses/EXP-0001", headers=token_headers(client))
    assert response.status_code == 200
    assert response.get_json()["id"] == "EXP-0001"
    assert client.get("/api/expenses/EXP-0001").status_code == 404


def test_delete_without_a_token_keeps_the_expense(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE[:1])
    assert client.delete("/api/expenses/EXP-0001").status_code == 400
    assert client.get("/api/expenses/EXP-0001").status_code == 200


def test_list_categories_includes_defaults(client: FlaskClient) -> None:
    response = client.get("/api/categories")
    assert response.status_code == 200
    assert "Food" in response.get_json()["categories"]


def test_add_category_trims_the_name_and_lists_it(client: FlaskClient) -> None:
    response = client.post(
        "/api/categories", json={"name": "  Pets "}, headers=token_headers(client)
    )
    assert response.status_code == 201
    assert response.get_json() == {"name": "Pets"}
    assert "Pets" in client.get("/api/categories").get_json()["categories"]


def test_duplicate_category_ignoring_case_is_refused(client: FlaskClient) -> None:
    response = client.post(
        "/api/categories", json={"name": "food"}, headers=token_headers(client)
    )
    assert response.status_code == 400
    assert "already exists" in error_message(response)


def test_add_category_needs_a_name(client: FlaskClient) -> None:
    response = client.post("/api/categories", json={}, headers=token_headers(client))
    assert response.status_code == 400
    assert error_message(response) == "Missing fields: name."
