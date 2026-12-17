"""Tests for the budgets, reports, export and import API (ADR 0015)."""

import io
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from pennytrack.csv_import import MAX_IMPORT_BYTES
from pennytrack.export import csv_bytes
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

TODAY = date(2026, 12, 17)
SAMPLE = (
    ("2026-11-10", "50.00", "Food", "Old groceries"),
    ("2026-12-01", "80.00", "Food", "Groceries"),
    ("2026-12-05", "30.00", "Transport", "Bus pass"),
)
IMPORT_CSV = (
    b"date,amount,category,description\r\n"
    b"2026-12-03,12.00,Food,Lunch\r\n"
    b"2026-12-04,6.50,Transport,Tram\r\n"
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def client(database: Path) -> FlaskClient:
    config = {"TESTING": True, "TODAY": lambda: TODAY}
    return create_app(database, config).test_client()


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


def post_json(client: FlaskClient, url: str, body: dict[str, Any]) -> Any:
    return client.post(url, json=body, headers=token_headers(client))


def upload(content: bytes, **fields: str) -> dict[str, Any]:
    return {"file": (io.BytesIO(content), "expenses.csv"), **fields}


def post_upload(client: FlaskClient, url: str, content: bytes, **fields: str) -> Any:
    data = upload(content, **fields)
    return client.post(url, data=data, headers=token_headers(client))


def error_message(response: Any) -> str:
    return response.get_json()["error"]["message"]


def test_no_budgets_gives_an_empty_list_for_this_month(client: FlaskClient) -> None:
    assert client.get("/api/budgets").get_json() == {"month": "2026-12", "budgets": []}


def test_set_budget_defaults_to_this_month(client: FlaskClient) -> None:
    response = post_json(client, "/api/budgets", {"category": "Food", "amount": "100"})
    assert response.status_code == 200
    assert response.get_json() == {
        "category": "Food",
        "effective_from": "2026-12",
        "amount": "100.00",
    }


def test_budget_statuses_use_exact_amounts(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    post_json(client, "/api/budgets", {"category": "Food", "amount": "100.00"})
    post_json(client, "/api/budgets", {"category": None, "amount": "500.00"})
    budgets = client.get("/api/budgets").get_json()["budgets"]
    assert budgets == [
        {
            "category": None,
            "amount": "500.00",
            "spent": "110.00",
            "remaining": "390.00",
            "percent_used": 22,
            "status": "OK",
        },
        {
            "category": "Food",
            "amount": "100.00",
            "spent": "80.00",
            "remaining": "20.00",
            "percent_used": 80,
            "status": "Approaching",
        },
    ]


def test_month_before_a_budget_starts_has_none(client: FlaskClient) -> None:
    post_json(client, "/api/budgets", {"category": "Food", "amount": "100.00"})
    response = client.get("/api/budgets?month=2026-11")
    assert response.get_json() == {"month": "2026-11", "budgets": []}


def test_bad_month_gives_400(client: FlaskClient) -> None:
    response = client.get("/api/budgets?month=2026-13")
    assert response.status_code == 400
    assert "Query parameter 'month'" in error_message(response)


def test_budget_needs_a_category_field(client: FlaskClient) -> None:
    response = post_json(client, "/api/budgets", {"amount": "100.00"})
    assert response.status_code == 400
    assert error_message(response) == "Missing fields: category."


def test_budget_amount_must_be_text(client: FlaskClient) -> None:
    response = post_json(client, "/api/budgets", {"category": "Food", "amount": 100})
    assert response.status_code == 400
    assert error_message(response) == "Amount must be text or Decimal, not int."


def test_stop_budget_from_a_later_month(client: FlaskClient) -> None:
    post_json(client, "/api/budgets", {"category": "Food", "amount": "100.00"})
    body = {"category": "Food", "effective_from": "2027-01"}
    response = post_json(client, "/api/budgets/stop", body)
    assert response.status_code == 200
    assert response.get_json() == {**body, "amount": None}
    assert client.get("/api/budgets?month=2027-01").get_json()["budgets"] == []
    assert len(client.get("/api/budgets").get_json()["budgets"]) == 1


def test_stopping_a_budget_that_is_not_running_gives_400(
    client: FlaskClient,
) -> None:
    response = post_json(client, "/api/budgets/stop", {"category": "Pets"})
    assert response.status_code == 400
    assert "no 'Pets' budget" in error_message(response)


def test_budget_changes_are_listed_oldest_first(client: FlaskClient) -> None:
    post_json(client, "/api/budgets", {"category": "Food", "amount": "100.00"})
    post_json(
        client, "/api/budgets/stop", {"category": "Food", "effective_from": "2027-01"}
    )
    changes = client.get("/api/budgets/changes").get_json()["changes"]
    assert [change["effective_from"] for change in changes] == ["2026-12", "2027-01"]


def test_setting_a_budget_needs_the_token(client: FlaskClient) -> None:
    response = client.post("/api/budgets", json={"category": None, "amount": "1"})
    assert response.status_code == 400
    assert client.get("/api/budgets/changes").get_json()["changes"] == []


def test_report_with_no_expenses(client: FlaskClient) -> None:
    assert client.get("/api/reports").get_json() == {
        "summary": {
            "count": 0,
            "total": "0.00",
            "average": None,
            "minimum": None,
            "maximum": None,
        },
        "by_category": [],
        "by_month": [],
    }


def test_report_figures(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    assert client.get("/api/reports").get_json() == {
        "summary": {
            "count": 3,
            "total": "160.00",
            "average": "53.33",
            "minimum": "30.00",
            "maximum": "80.00",
        },
        "by_category": [
            {"category": "Food", "count": 2, "total": "130.00"},
            {"category": "Transport", "count": 1, "total": "30.00"},
        ],
        "by_month": [
            {"month": "2026-11", "count": 1, "total": "50.00"},
            {"month": "2026-12", "count": 2, "total": "110.00"},
        ],
    }


def test_report_for_a_date_range(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    report = client.get("/api/reports?start=2026-12-01").get_json()
    assert report["summary"]["count"] == 2


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("start=2026-12-10&end=2026-12-01", "start date cannot be after"),
        ("month=2026-12", "Unknown query parameters: month."),
    ],
)
def test_bad_report_parameters_give_400(
    client: FlaskClient, query: str, message: str
) -> None:
    response = client.get(f"/api/reports?{query}")
    assert response.status_code == 400
    assert message in error_message(response)


def test_export_downloads_the_same_csv_as_the_menu(
    client: FlaskClient, database: Path
) -> None:
    seed(database, SAMPLE)
    response = client.get("/api/export")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    disposition = response.headers["Content-Disposition"]
    assert disposition == 'attachment; filename="pennytrack-export.csv"'
    assert response.data == csv_bytes(SqliteExpenseRepository(database).list_all())


def test_export_for_a_date_range(client: FlaskClient, database: Path) -> None:
    seed(database, SAMPLE)
    data = client.get("/api/export?start=2026-12-01").data
    assert b"Groceries" in data
    assert b"Old groceries" not in data


def test_preview_lists_rows_and_saves_nothing(client: FlaskClient) -> None:
    response = post_upload(client, "/api/import/preview", IMPORT_CSV)
    assert response.status_code == 200
    assert response.get_json() == {
        "rows_read": 2,
        "new": 2,
        "duplicates": 0,
        "can_import": True,
        "errors": [],
        "rows": [
            {
                "row": 2,
                "date": "2026-12-03",
                "amount": "12.00",
                "category": "Food",
                "description": "Lunch",
                "duplicate_of": None,
            },
            {
                "row": 3,
                "date": "2026-12-04",
                "amount": "6.50",
                "category": "Transport",
                "description": "Tram",
                "duplicate_of": None,
            },
        ],
    }
    assert client.get("/api/expenses").get_json()["total"] == 0


def test_preview_reports_each_bad_row(client: FlaskClient) -> None:
    content = IMPORT_CSV + b"2026-12-40,1.00,Food,Bad day\r\n"
    plan = post_upload(client, "/api/import/preview", content).get_json()
    assert (plan["rows_read"], plan["can_import"]) == (3, False)
    assert [error["row"] for error in plan["errors"]] == [4]


def test_preview_marks_duplicates(client: FlaskClient, database: Path) -> None:
    seed(database, [("2026-12-03", "12.00", "Food", "Lunch")])
    plan = post_upload(client, "/api/import/preview", IMPORT_CSV).get_json()
    assert (plan["new"], plan["duplicates"]) == (1, 1)
    assert plan["rows"][0]["duplicate_of"] == "already stored as EXP-0001"


def test_import_backs_up_then_saves(client: FlaskClient) -> None:
    response = post_upload(client, "/api/import", IMPORT_CSV)
    assert response.status_code == 200
    body = response.get_json()
    assert (body["imported"], body["ids"]) == (2, ["EXP-0001", "EXP-0002"])
    assert body["backup"].endswith("test.db.pre-import-0001.bak")
    assert client.get("/api/expenses").get_json()["total"] == 2


def test_import_with_a_bad_row_saves_nothing(
    client: FlaskClient, database: Path
) -> None:
    content = IMPORT_CSV + b"2026-12-40,1.00,Food,Bad day\r\n"
    response = post_upload(client, "/api/import", content)
    assert response.status_code == 400
    assert "rows with errors" in error_message(response)
    assert client.get("/api/expenses").get_json()["total"] == 0
    assert list(database.parent.glob("*.pre-import-*")) == []


def test_import_skips_duplicates_by_default(
    client: FlaskClient, database: Path
) -> None:
    seed(database, [("2026-12-03", "12.00", "Food", "Lunch")])
    body = post_upload(client, "/api/import", IMPORT_CSV).get_json()
    assert body["ids"] == ["EXP-0002"]


def test_import_can_include_duplicates(client: FlaskClient, database: Path) -> None:
    seed(database, [("2026-12-03", "12.00", "Food", "Lunch")])
    response = post_upload(client, "/api/import", IMPORT_CSV, include_duplicates="true")
    assert response.get_json()["imported"] == 2


def test_include_duplicates_must_be_true_or_false(client: FlaskClient) -> None:
    response = post_upload(
        client, "/api/import", IMPORT_CSV, include_duplicates="maybe"
    )
    assert response.status_code == 400
    assert "true or false" in error_message(response)


def test_import_needs_a_file(client: FlaskClient) -> None:
    response = client.post(
        "/api/import", data={"other": "x"}, headers=token_headers(client)
    )
    assert response.status_code == 400
    assert "Unknown fields: other." in error_message(response)
    response = client.post("/api/import", data={}, headers=token_headers(client))
    assert "form field named 'file'" in error_message(response)


def test_preview_refuses_unknown_form_fields(client: FlaskClient) -> None:
    response = post_upload(
        client, "/api/import/preview", IMPORT_CSV, include_duplicates="true"
    )
    assert response.status_code == 400
    assert error_message(response) == "Unknown fields: include_duplicates."


def test_file_over_the_limit_is_refused(client: FlaskClient) -> None:
    content = b"x" * (MAX_IMPORT_BYTES + 1)
    response = post_upload(client, "/api/import/preview", content)
    assert response.status_code == 400
    assert "larger than the import limit" in error_message(response)


def test_file_that_is_not_utf8_is_refused(client: FlaskClient) -> None:
    response = post_upload(client, "/api/import/preview", b"date\r\n\xff\xfe\r\n")
    assert response.status_code == 400
    assert "not UTF-8" in error_message(response)


def test_import_needs_the_token(client: FlaskClient) -> None:
    response = client.post("/api/import", data=upload(IMPORT_CSV))
    assert response.status_code == 400
    assert client.get("/api/expenses").get_json()["total"] == 0
