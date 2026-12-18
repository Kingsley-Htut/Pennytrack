"""Journey: every page with awkward data (NFR-03, NFR-05, FR-02).

One database holds text that looks like HTML, quotes, accents, text a
spreadsheet would run as a formula, the largest amount allowed, enough
expenses to need a second page, more categories than a chart shows, budgets,
and a currency symbol that looks like an HTML tag. Every page must still
open, show user text as text (escaped), and keep one main heading. All data
is synthetic.
"""

from urllib.parse import quote

import pytest
from flask.testing import FlaskClient
from helpers import (
    add_expense,
    api_post,
    browser,
    csv_file,
    follow,
    preview_file,
    seed,
    submit,
    text,
)

SCRIPT = "<script>alert({})</script>"
HTML_CATEGORY = SCRIPT.format(1)
HTML_DESCRIPTION = '"Quotes" & ' + SCRIPT.format(2)
TYPED = SCRIPT.format(3)
SYMBOL = "<s>"
CATEGORIES = (
    "Food",
    "Transport",
    "Housing",
    "Utilities",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)


def escaped(value: str) -> str:
    """Return text as it must appear in HTML once escaped."""
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&#34;")
    )


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> FlaskClient:
    """One awkward database for every test in this file. Tests only read it."""
    database = tmp_path_factory.mktemp("awkward") / "test.db"
    seed(
        database,
        [
            (
                f"2026-{number % 12 + 1:02d}-{number % 27 + 1:02d}",
                f"{number + 1}.25",
                CATEGORIES[number % len(CATEGORIES)],
                f"Sample expense {number + 1}",
            )
            for number in range(30)
        ],
    )
    client = browser(database)
    add_expense(client, "2026-12-14", "5.00", "Food", "=HYPERLINK(1)")
    add_expense(client, "2026-12-15", "12.34", "\u00c9picerie", "Caf\u00e9 cr\u00e8me")
    add_expense(client, "2026-12-16", "999999999.99", HTML_CATEGORY, HTML_DESCRIPTION)
    api_post(client, "/api/categories", {"name": SCRIPT.format(4)})
    api_post(client, "/api/budgets", {"category": HTML_CATEGORY, "amount": "100.00"})
    api_post(client, "/api/budgets", {"category": None, "amount": "50.00"})
    page = follow(client, submit(client, "/settings", {"currency_symbol": SYMBOL}))
    assert f"Amounts are now shown with {escaped(SYMBOL)}" in page
    return client


BUDGET = quote(f"category:{HTML_CATEGORY}")
PAGES = [
    "/",
    "/?month=2026-12&compare=2026-11&from=2026-01&to=2026-12",
    "/expenses",
    "/expenses?page=2",
    "/expenses?sort=amount&order=asc",
    f"/expenses?q={quote(TYPED)}",
    f"/expenses?category={quote(HTML_CATEGORY)}",
    "/expenses/new",
    "/expenses/EXP-0033/edit",
    "/expenses/EXP-0033/delete",
    "/categories",
    "/budgets",
    "/budgets?month=2026-11",
    "/budgets/set",
    f"/budgets/set?budget={BUDGET}&month=2026-12",
    f"/budgets/stop?budget={BUDGET}&month=2026-12",
    "/reports",
    "/reports?start=2026-12-01&end=2026-12-31",
    "/import-export",
    "/settings",
]
TYPED_BY_MISTAKE = [
    f"/?month={quote(TYPED)}",
    f"/expenses?min={quote(TYPED)}",
    f"/budgets?month={quote(TYPED)}",
    f"/reports?start={quote(TYPED)}",
    f"/import-export/export?start={quote(TYPED)}",
]


@pytest.mark.parametrize("url", PAGES)
def test_every_page_opens_and_shows_user_text_as_text(
    client: FlaskClient, url: str
) -> None:
    response = client.get(url)
    assert response.status_code == 200
    body = text(response)
    assert "<script>alert" not in body
    assert SYMBOL not in body
    assert body.count("<h1") == 1


@pytest.mark.parametrize("url", TYPED_BY_MISTAKE)
def test_a_value_typed_by_mistake_is_shown_back_as_text(
    client: FlaskClient, url: str
) -> None:
    response = client.get(url)
    assert response.status_code == 400
    body = text(response)
    assert "<script>alert" not in body
    assert escaped(TYPED) in body
    assert body.count("<h1") == 1


@pytest.mark.parametrize("url", ["/expenses/EXP-9999/edit", "/no-such-page"])
def test_unknown_addresses_get_the_error_page(client: FlaskClient, url: str) -> None:
    response = client.get(url)
    assert response.status_code == 404
    assert text(response).count("<h1") == 1


def test_the_awkward_values_are_shown_exactly(client: FlaskClient) -> None:
    expenses = text(client.get("/expenses"))
    assert escaped(HTML_DESCRIPTION) in expenses
    assert escaped(HTML_CATEGORY) in expenses
    assert "Caf\u00e9 cr\u00e8me" in expenses
    assert "=HYPERLINK(1)" in expenses
    assert f"{escaped(SYMBOL)} 999,999,999.99" in expenses
    budgets = text(client.get("/budgets"))
    assert escaped(HTML_CATEGORY) in budgets
    assert "Exceeded" in budgets
    assert escaped(SCRIPT.format(4)) in text(client.get("/categories"))


def test_the_list_is_split_into_pages_of_25(client: FlaskClient) -> None:
    first = client.get("/api/expenses").get_json()
    assert (first["total"], first["pages"], len(first["expenses"])) == (33, 2, 25)
    second = client.get("/api/expenses?page=2").get_json()
    assert len(second["expenses"]) == 8
    assert "Sample expense" in text(client.get("/expenses?page=2"))


def test_an_import_preview_shows_file_text_as_text(client: FlaskClient) -> None:
    content = csv_file(
        f"2026-12-10,1.00,Food,{SCRIPT.format(5)}",
        f"2026-12-11,{SCRIPT.format(6)},Food,Bad amount",
    )
    response = preview_file(client, content, name=f"{SCRIPT.format(7)}.csv")
    assert response.status_code == 200
    body = text(response)
    assert "<script>alert" not in body
    assert escaped(SCRIPT.format(5)) in body
