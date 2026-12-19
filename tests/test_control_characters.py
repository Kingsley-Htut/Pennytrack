"""Control characters in typed and imported text (issue #46).

Text that people type or import must not contain control characters
(U+0000 to U+001F and U+007F): they are invisible, can upset the terminal and
other programs, and NUL even ends text early inside SQLite. Every way in is
checked: the menu, the web forms, the JSON API, new custom categories and CSV
import. Stored data and 1.0 data being migrated are read as before, so older
data is never refused.
"""

import datetime
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fakes import InMemoryRepository
from flask import Flask
from flask.testing import FlaskClient

from pennytrack.cli import Cli
from pennytrack.csv_import import plan_import
from pennytrack.json_migration import migrate_json_to_sqlite
from pennytrack.services import ExpenseService
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.validation import ValidationError, require_plain_text, require_text
from pennytrack.web import create_app

CONTROL = ["\x00", "\t", "\n", "\r", "\x1b", "\x7f"]


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "control.db"


@pytest.fixture
def app(database: Path) -> Flask:
    return create_app(
        database,
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "TODAY": lambda: datetime.date(2026, 12, 17),
        },
    )


@pytest.fixture
def client(app: Flask) -> Iterator[FlaskClient]:
    with app.test_client() as test_client:
        yield test_client


def stored(database: Path) -> list[tuple[str, str]]:
    expenses = SqliteExpenseRepository(database).list_all()
    return [(item.category, item.description) for item in expenses]


@pytest.mark.parametrize("char", CONTROL)
def test_plain_text_refuses_a_control_character_anywhere(char: str) -> None:
    for value in (f"a{char}b", f"Lunch {char}x"):
        with pytest.raises(ValidationError, match="Description cannot contain"):
            require_plain_text(value, "Description")


def test_tabs_and_line_breaks_around_the_text_are_trimmed_like_spaces() -> None:
    assert require_plain_text("\tLunch\r\n", "Description") == "Lunch"


def test_plain_text_accepts_letters_symbols_and_emoji() -> None:
    assert require_plain_text("  Café, crème & 🍰  ", "Description") == (
        "Café, crème & 🍰"
    )


def test_plain_text_still_refuses_blank_text() -> None:
    with pytest.raises(ValidationError, match="cannot be empty"):
        require_plain_text("   ", "Category")


def test_stored_text_is_still_read_as_before() -> None:
    assert require_text("Tab\there", "Description") == "Tab\there"


@pytest.mark.parametrize("char", ["\x00", "\x1b"])
def test_a_custom_category_page_refuses_control_characters(
    client: FlaskClient, database: Path, char: str
) -> None:
    response = client.post("/categories", data={"name": f"{char}Pets"})
    assert response.status_code == 400
    assert "cannot contain" in response.get_data(as_text=True)
    assert SqliteExpenseRepository(database).list_custom_categories() == []


def test_the_expense_form_refuses_control_characters(
    client: FlaskClient, database: Path
) -> None:
    form = {
        "date": "2026-12-10",
        "amount": "12.50",
        "category": "Food",
        "description": "Lunch\x00",
    }
    response = client.post("/expenses/new", data=form)
    assert response.status_code == 400
    assert "Description cannot contain" in response.get_data(as_text=True)
    assert stored(database) == []


@pytest.mark.parametrize("field", ["category", "description"])
def test_the_api_refuses_control_characters_in_an_expense(
    client: FlaskClient, database: Path, field: str
) -> None:
    body = {"date": "2026-12-10", "amount": "12.50", "category": "Food"}
    body["description"] = "Lunch"
    body[field] = "Line\nbreak"
    response = client.post("/api/expenses", json=body)
    assert response.status_code == 400
    assert "cannot contain" in response.get_json()["error"]["message"]
    assert stored(database) == []


def test_the_api_refuses_control_characters_in_a_budget_category(
    client: FlaskClient,
) -> None:
    body = {"category": "Pets\x01", "amount": "80.00", "effective_from": "2026-12"}
    response = client.post("/api/budgets", json=body)
    assert response.status_code == 400
    assert "cannot contain" in response.get_json()["error"]["message"]
    assert client.get("/api/budgets/changes").get_json()["changes"] == []


def test_a_csv_row_with_a_control_character_is_an_error() -> None:
    text = (
        "date,amount,category,description\n"
        "2026-12-01,5.00,Food,Fine\n"
        '2026-12-02,6.00,Food,"Two\nlines"\n'
    )
    plan = plan_import(text, [])
    assert [error.row_number for error in plan.errors] == [3]
    assert "Description cannot contain" in plan.errors[0].message


def test_the_menu_asks_again_for_a_description_with_a_control_character() -> None:
    answers = iter(["1", "2026-12-10", "12.50", "Food", "Lunch\x1b[D", "Lunch", "9"])
    output: list[str] = []
    service = ExpenseService(InMemoryRepository())
    Cli(service, input_fn=lambda _prompt: next(answers), output_fn=output.append).run()
    assert any("Description cannot contain" in line for line in output)
    assert [item.description for item in service.list_expenses()] == ["Lunch"]


def test_a_new_category_typed_in_the_menu_is_checked() -> None:
    answers = iter(["1", "2026-12-10", "12.50", "Pets\x07", "Pets", "Vet", "9"])
    output: list[str] = []
    service = ExpenseService(InMemoryRepository())
    Cli(service, input_fn=lambda _prompt: next(answers), output_fn=output.append).run()
    assert any("Category cannot contain" in line for line in output)
    assert [item.category for item in service.list_expenses()] == ["Pets"]


def test_1_0_data_with_a_control_character_still_migrates(tmp_path: Path) -> None:
    source = tmp_path / "expenses.json"
    record = {
        "id": "EXP-0001",
        "date": "2026-10-03",
        "amount": "4.50",
        "category": "Food",
        "description": "Coffee\x1b[D",
    }
    source.write_text(json.dumps({"version": 1, "expenses": [record]}), "utf-8")
    database = tmp_path / "migrated.db"
    migrate_json_to_sqlite(source, database)
    assert stored(database) == [("Food", "Coffee\x1b[D")]
