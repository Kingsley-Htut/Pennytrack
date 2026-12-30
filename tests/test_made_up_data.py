"""Made-up data for looking around, on the whole website and Postgres (FR-57)."""

import datetime
import json
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html import unescape

import psycopg
import pytest
from flask import Flask
from flask.testing import FlaskClient
from test_import_everything import content_of, empty, preview, token
from test_member_pages_database import operator, people, send, site
from test_postgres_drafts import copy_to
from test_sign_in import BASE, get
from werkzeug.test import TestResponse

from pennytrack.budgets import Month, budgets_in_effect
from pennytrack_hosted.made_up_data import made_up_budgets, made_up_expenses
from pennytrack_hosted.postgres_storage import MadeUp, PostgresStorage
from pennytrack_hosted.request_database import use_account

__all__ = ["operator", "people", "site"]

NOW = datetime.datetime(2026, 12, 30, 1, tzinfo=datetime.UTC)
ADD, REMOVE = "/made-up-data/add", "/made-up-data/remove"
OWN = {"date": "2026-12-28", "amount": "92.40", "category": "Food"}
# The same words as a made-up one. Only the mark tells them apart.
OWN |= {"description": "Weekly groceries"}


@pytest.fixture(autouse=True)
def december(site: Flask) -> None:
    site.config["NOW"] = lambda: NOW


@pytest.fixture
def sam(people: dict[str, FlaskClient]) -> FlaskClient:
    """Sam's browser, with an account without expenses."""
    empty(people["sam"])
    return people["sam"]


def words(page: TestResponse) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page.text)).split())


def after(browser: FlaskClient, reply: TestResponse) -> str:
    """Follow a redirect, as often as needed, and return what the page says."""
    while reply.status_code in (302, 303):
        reply = get(browser, reply.headers["Location"])
    assert reply.status_code == 200
    return words(reply)


def api(browser: FlaskClient, method: str, path: str, **json: object) -> TestResponse:
    headers = {"X-CSRFToken": token(browser)}
    return browser.open(path, method=method, json=json, headers=headers, base_url=BASE)


def counts(browser: FlaskClient) -> tuple[int, int]:
    summary = content_of(browser)["summary"]
    return summary["expenses"], summary["budget_changes"]


# The data


@pytest.mark.parametrize(
    "day",
    ["2026-01-01", "2026-12-30", "2028-02-29", "2027-03-31"],
)
def test_the_data_fits_any_day(day: str) -> None:
    today = datetime.date.fromisoformat(day)
    expenses = list(made_up_expenses(today))
    assert len(expenses) == 98
    assert max(expense.date for expense in expenses) <= today
    months = Counter(Month.of(expense.date) for expense in expenses)
    assert len(months) == 7 and Month.of(today) in months
    budgets = made_up_budgets(today)
    assert len(budgets_in_effect(budgets, Month.of(today))) == 4


# Adding


def test_a_new_account_can_be_filled(sam: FlaskClient) -> None:
    assert 'action="/made-up-data/add"' in get(sam, "/welcome").text
    assert "Add made-up data" in words(get(sam, "/settings"))
    page = after(sam, send(sam, ADD))
    assert "Made-up data was added. You can remove it at any time." in page
    assert "Some of this is made-up data. Remove it" in page
    assert counts(sam) == (98, 5)
    settings = words(get(sam, "/settings"))
    assert "Some of your data is made up: 98 expenses and 5 budget changes." in settings
    assert "Add made-up data" not in settings
    # All three states of a budget.
    levels = {
        budget["level"]
        for budget in get(sam, "/api/budgets").get_json()["budgets"]
        if "level" in budget
    } or set(re.findall(r"\b(OK|Approaching|Exceeded)\b", words(get(sam, "/budgets"))))
    assert len(levels) == 3


def test_an_account_with_expenses_is_not_filled(people: dict[str, FlaskClient]) -> None:
    sam = people["sam"]
    assert "Add made-up data" not in words(get(sam, "/settings"))
    assert "Some of this is made-up data" not in words(get(sam, "/"))
    page = after(sam, send(sam, ADD))
    assert "can be added only to an account without expenses" in page
    assert counts(sam) == (1, 0)


def test_own_budgets_are_not_mixed_with_made_up_ones(sam: FlaskClient) -> None:
    send(sam, "/budgets/set", budget="overall", month="2026-12", amount="1.00")
    send(sam, ADD)
    assert counts(sam) == (98, 1)
    assert "98 expenses will be deleted." in words(get(sam, REMOVE))
    send(sam, REMOVE)
    assert content_of(sam)["budget_changes"][0]["amount"] == "1.00"


def test_many_clicks_fill_it_once(site: Flask, sam: FlaskClient) -> None:
    secret, copies = token(sam), [copy_to(site, sam) for _ in range(4)]
    start = threading.Barrier(4)

    def press(copy: FlaskClient) -> int:
        start.wait(20)
        return copy.post(ADD, data={"csrf_token": secret}, base_url=BASE).status_code

    with ThreadPoolExecutor(4) as crowd:
        assert list(crowd.map(press, copies)) == [303] * 4
    assert counts(sam) == (98, 5)
    assert "there already" in after(sam, send(sam, ADD))


# Removing


def test_only_made_up_data_is_removed(sam: FlaskClient) -> None:
    send(sam, ADD)
    # One of their own that says the same, a changed one, and a changed budget.
    send(sam, "/expenses/new", **OWN)
    api(sam, "PATCH", "/api/expenses/EXP-0003", amount="1.23")
    page = get(sam, "/expenses/EXP-0004/edit").text
    stamp = re.search(r'name="stamp" value="([^"]+)"', page)
    assert stamp is not None
    changed = {**OWN, "description": "Changed on the page", "stamp": stamp[1]}
    assert send(sam, "/expenses/EXP-0004/edit", **changed).status_code == 302
    send(sam, "/budgets/set", budget="category:Food", month="2026-10", amount="7.00")
    send(sam, "/categories", name="Hobby")
    before = {item["id"]: item for item in content_of(sam)["expenses"]}

    assert "96 expenses and 4 budget changes will be deleted." in words(
        get(sam, REMOVE)
    )
    # Looking at the question deletes nothing.
    assert counts(sam) == (99, 5)
    page = after(sam, send(sam, REMOVE))
    assert "The made-up data is gone: 96 expenses and 4 budget changes." in page
    assert "Some of this is made-up data" not in page

    left = content_of(sam)
    kept = [before[number] for number in ("EXP-0003", "EXP-0004", "EXP-0099")]
    assert left["expenses"] == kept
    assert left["budget_changes"] == [
        {"category": "Food", "from": "2026-10", "amount": "7.00"}
    ]
    assert left["custom_categories"] == ["Hobby"]
    assert "There is no made-up data to remove." in after(sam, send(sam, REMOVE))
    assert "There is no made-up data to remove." in after(sam, get(sam, REMOVE))
    assert content_of(sam)["expenses"] == kept


def test_it_can_be_added_again_afterwards(sam: FlaskClient) -> None:
    for _ in range(2):
        send(sam, ADD)
        assert counts(sam) == (98, 5)
        page = after(sam, send(sam, REMOVE))
        assert "The made-up data is gone" in page and "Look around first" in page
        assert counts(sam) == (0, 0)


def test_an_edit_that_is_not_saved_yet_wins(
    hosted_database: str, sam: FlaskClient, operator: psycopg.Connection
) -> None:
    """Removing waits for it, looks again, and keeps the expense."""
    send(sam, ADD)
    row = operator.execute(
        "SELECT account_id FROM pennytrack.google_identities "
        "WHERE email = 'sam@example.com'"
    ).fetchone()
    assert row is not None
    secret = token(sam)
    with ThreadPoolExecutor(1) as other:
        with psycopg.connect(hosted_database) as connection:
            use_account(connection, row[0])
            storage = PostgresStorage(connection, row[0], for_change=True)
            storage.update(storage.get("EXP-0005"))
            form = {"csrf_token": secret}
            removing = other.submit(sam.post, REMOVE, data=form, base_url=BASE)
            with pytest.raises(TimeoutError):
                removing.result(0.5)
        assert removing.result(20).status_code == 303
    assert [item["id"] for item in content_of(sam)["expenses"]] == ["EXP-0005"]


def test_one_member_s_made_up_data_is_nobody_else_s(
    people: dict[str, FlaskClient], sam: FlaskClient
) -> None:
    kim = people["kim"]
    empty(kim)
    send(sam, ADD)
    send(kim, ADD)
    send(kim, REMOVE)
    assert counts(sam) == (98, 5)
    assert counts(kim) == (0, 0)


def test_postgres_lets_the_website_delete_made_up_budgets_only(
    hosted_database: str, sam: FlaskClient, operator: psycopg.Connection
) -> None:
    """Even if the code forgets the mark, everybody's own budgets stay."""
    send(sam, "/budgets/set", budget="overall", month="2020-01", amount="1.00")
    operator.execute(
        "INSERT INTO pennytrack.budget_changes "
        "(account_id, category, effective_from, amount_cents, made_up) "
        "SELECT account_id, 'Food', '2020-01-01', 100, true "
        "FROM pennytrack.google_identities"
    )
    row = operator.execute(
        "SELECT account_id FROM pennytrack.google_identities "
        "WHERE email = 'sam@example.com'"
    ).fetchone()
    assert row is not None
    with psycopg.connect(hosted_database) as website:
        use_account(website, row[0])
        gone = website.execute("DELETE FROM pennytrack.budget_changes")
        assert gone.rowcount == 1
    left = operator.execute(
        "SELECT made_up, count(*) FROM pennytrack.budget_changes "
        "GROUP BY made_up ORDER BY made_up"
    ).fetchall()
    # Sam's own one, and Kim's made-up one.
    assert left == [(False, 1), (True, 1)]


# Together with other steps


def test_importing_everything_names_the_made_up_data(sam: FlaskClient) -> None:
    own = json.dumps(content_of(sam)).encode()
    send(sam, ADD)
    page = preview(sam, own)
    assert page.status_code == 409
    assert "Of these, 98 are made up: remove them in Settings." in words(page)


def test_after_an_import_nothing_counts_as_made_up(
    sam: FlaskClient, operator: psycopg.Connection
) -> None:
    send(sam, ADD)
    own = json.dumps(content_of(sam)).encode()
    send(sam, REMOVE)
    code = re.search(r'name="draft" value="([^"]+)"', preview(sam, own).text)
    assert code is not None
    send(sam, "/import-export/everything/import", draft=code[1])
    assert counts(sam) == (98, 5)
    marked = operator.execute(
        "SELECT count(*) FROM pennytrack.expenses WHERE made_up"
    ).fetchone()
    assert marked == (0,)
    assert "There is no made-up data to remove." in after(sam, get(sam, REMOVE))


def test_an_import_takes_over_made_up_budgets(
    sam: FlaskClient, operator: psycopg.Connection
) -> None:
    send(sam, ADD)
    own = json.dumps(content_of(sam)).encode()
    operator.execute("DELETE FROM pennytrack.expenses WHERE made_up")
    code = re.search(r'name="draft" value="([^"]+)"', preview(sam, own).text)
    assert code is not None
    send(sam, "/import-export/everything/import", draft=code[1])
    send(sam, REMOVE)
    assert counts(sam) == (98, 5)


def test_nothing_is_false() -> None:
    assert not MadeUp()
    assert MadeUp(expenses=1) and MadeUp(budget_changes=1)
