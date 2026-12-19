"""Tests for the Categories page at /categories (Step 25b, FR-13)."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pennytrack.models import NewExpense
from pennytrack.services import DEFAULT_CATEGORIES
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack.web import create_app

TODAY = date(2026, 12, 17)
NOTE = "Categories cannot be renamed or deleted in this version of PennyTrack."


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


def spend(database: Path, categories: Iterable[str]) -> None:
    """Store one synthetic expense in each category, as EXP-0001 and so on."""
    SqliteExpenseRepository(database).add_many(
        NewExpense(
            date=date(2026, 12, 1),
            amount=Decimal("4.50"),
            category=category,
            description="Item",
        )
        for category in categories
    )


def custom(database: Path) -> list[str]:
    return SqliteExpenseRepository(database).list_custom_categories()


def text(response) -> str:
    return response.get_data(as_text=True)


def rows(body: str) -> list[tuple[str, ...]]:
    """Return each table row as (name, kind, expenses, link text)."""
    table = body.split("<caption>Categories, sorted by name</caption>")[1]
    table = table.split("</table>")[0]
    found = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.DOTALL)[1:]:
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.DOTALL)
        found.append(tuple(re.sub(r"<[^>]+>", "", cell).strip() for cell in cells))
    return found


def add(client: FlaskClient, name: str, **fields: str):
    return client.post("/categories", data={"name": name, **fields})


def csrf_token(body: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', body)
    assert match is not None
    return match.group(1)


# The list ------------------------------------------------------------------


def test_categories_link_sits_between_reports_and_import(client: FlaskClient) -> None:
    body = text(client.get("/expenses"))
    assert body.count('<a href="/categories">Categories</a>') == 2
    reports = body.index('<a href="/reports">Reports</a>')
    categories = body.index('<a href="/categories">Categories</a>')
    imports = body.index('<a href="/import-export">Import / Export</a>')
    assert reports < categories < imports
    page = text(client.get("/categories"))
    assert page.count('<a href="/categories" aria-current="page">Categories</a>') == 2


def test_with_no_expenses_the_defaults_are_listed(client: FlaskClient) -> None:
    response = client.get("/categories")
    body = text(response)
    assert response.status_code == 200
    assert "<title>Categories - PennyTrack</title>" in body
    assert body.count("<h1>") == 1
    expected = [
        (name, "Default", "0", "")
        for name in sorted(DEFAULT_CATEGORIES, key=str.casefold)
    ]
    assert rows(body) == expected


def test_each_row_shows_its_kind_count_and_a_link(
    client: FlaskClient, database: Path
) -> None:
    add(client, "Pets")
    spend(database, ["Food", "food", "Gifts", "Food"])
    found = {row[0]: row[1:] for row in rows(text(client.get("/categories")))}
    assert found["Food"] == ("Default", "3", "Show Food expenses")
    assert found["Gifts"] == ("From expenses", "1", "Show Gifts expenses")
    assert found["Pets"] == ("Custom", "0", "")
    assert "food" not in found


def test_the_link_opens_the_expenses_in_that_category(
    client: FlaskClient, database: Path
) -> None:
    spend(database, ["Food", "food", "Gifts"])
    body = text(client.get("/categories"))
    assert '<a href="/expenses?category=Food">Show Food expenses</a>' in body
    listed = text(client.get("/expenses?category=Food"))
    assert re.findall(r'<th scope="row" class="nowrap">(EXP-[0-9]+)</th>', listed) == [
        "EXP-0001",
        "EXP-0002",
    ]


def test_page_explains_the_kinds_and_what_cannot_be_done(client: FlaskClient) -> None:
    body = text(client.get("/categories"))
    assert '"From expenses" means that only an expense uses the name' in body
    assert NOTE in body


def test_page_escapes_category_names(client: FlaskClient, database: Path) -> None:
    spend(database, ["<b>Odd</b>"])
    body = text(client.get("/categories"))
    assert "<b>Odd</b>" not in body
    assert '<th scope="row">&lt;b&gt;Odd&lt;/b&gt;</th>' in body
    assert "Show &lt;b&gt;Odd&lt;/b&gt; expenses" in body
    assert 'href="/expenses?category=%3Cb%3EOdd%3C/b%3E"' in body


# Adding --------------------------------------------------------------------


def test_adding_a_category_stores_it_and_says_so(
    client: FlaskClient, database: Path
) -> None:
    response = add(client, "  Pets  ")
    assert response.status_code == 302
    assert response.headers["Location"] == "/categories"
    assert custom(database) == ["Pets"]
    body = text(client.get("/categories"))
    assert "The category Pets was added." in body
    assert ("Pets", "Custom", "0", "") in rows(body)
    assert "The category Pets was added." not in text(client.get("/categories"))


def test_a_new_category_can_be_chosen_at_once(client: FlaskClient) -> None:
    add(client, "Pets")
    assert '<option value="category:Pets"' in text(client.get("/budgets/set"))
    assert '<option value="Pets"' in text(client.get("/expenses"))


def test_an_empty_name_is_refused(client: FlaskClient, database: Path) -> None:
    response = add(client, "   ")
    body = text(response)
    assert response.status_code == 400
    assert "<title>Error: Categories - PennyTrack</title>" in body
    assert '<a href="#name">Enter a category name.</a>' in body
    assert 'aria-invalid="true"' in body
    assert "<caption>Categories, sorted by name</caption>" in body
    assert custom(database) == []


def test_a_listed_name_is_refused_ignoring_case(
    client: FlaskClient, database: Path
) -> None:
    response = add(client, "food")
    body = text(response)
    assert response.status_code == 400
    assert "The category &#39;food&#39; already exists." in body
    assert 'id="name" name="name" value="food"' in body
    assert custom(database) == []


def test_a_name_used_only_by_an_expense_is_refused(
    client: FlaskClient, database: Path
) -> None:
    spend(database, ["Gifts"])
    response = add(client, "GIFTS")
    assert response.status_code == 400
    assert "already exists" in text(response)
    assert custom(database) == []


def test_the_form_keeps_and_escapes_what_was_typed(client: FlaskClient) -> None:
    add(client, "<i>Pets</i>")
    body = text(add(client, "<i>PETS</i>"))
    assert 'value="&lt;i&gt;PETS&lt;/i&gt;"' in body
    assert "<i>PETS</i>" not in body


# Safety --------------------------------------------------------------------


def test_changes_without_the_token_are_refused(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    response = add(client, "Pets")
    assert response.status_code == 400
    assert "This form has expired" in text(response)
    assert custom(database) == []


def test_the_form_carries_a_working_token(database: Path) -> None:
    client = build_app(database, WTF_CSRF_ENABLED=True).test_client()
    token = csrf_token(text(client.get("/categories")))
    assert add(client, "Pets", csrf_token=token).status_code == 302
    assert custom(database) == ["Pets"]


def test_get_requests_never_add_a_category(client: FlaskClient, database: Path) -> None:
    client.get("/categories?name=Pets")
    assert custom(database) == []
    assert client.put("/categories", data={"name": "Pets"}).status_code == 405
    assert custom(database) == []


def test_every_address_in_the_page_is_local(
    client: FlaskClient, database: Path
) -> None:
    spend(database, ["Food"])
    body = text(client.get("/categories"))
    for marker in ('href="', 'src="', 'action="'):
        for part in body.split(marker)[1:]:
            assert part.startswith(("/", "#")), part[:40]
