"""From the Mac app to the website with a complete export, on Postgres (FR-55)."""

import datetime
import io
import json
import re
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from html import unescape
from pathlib import Path

import psycopg
import pytest
from flask import Flask
from flask.testing import FlaskClient
from helpers import build_app
from test_member_pages_database import operator, people, send, site
from test_postgres_drafts import copy_to, pass_time
from test_sign_in import BASE, get
from werkzeug.test import TestResponse

from pennytrack.budgets import BudgetChange, Month
from pennytrack.models import NewExpense
from pennytrack.sqlite_repository import SqliteExpenseRepository
from pennytrack_hosted import everything_pages
from pennytrack_hosted.postgres_storage import PostgresStorage

__all__ = ["operator", "people", "site"]

EVERYTHING = "/import-export/everything"
DECEMBER = Month(2026, 12)


def awkward_mac(folder: Path) -> SqliteExpenseRepository:
    """A Mac database with what is hard to move."""
    mac = SqliteExpenseRepository(folder / "mac.db")
    day = datetime.date(2026, 11, 30)
    amounts = ("0.01", "0.10", "0.29", "999999999.99", "19.99")
    words = ("Tea", "Stra\u00dfe", "\u98df\u8d39 \U0001f370", "=1+1", 'It\'s "5%"')
    mac.add_many(
        NewExpense(
            day + datetime.timedelta(n), Decimal(amounts[n % 5]), "Food", words[n % 5]
        )
        for n in range(60)
    )
    # Numbers with gaps, and an account that does not begin at 1.
    for number in (1, 2, 30, 59):
        mac.delete(f"EXP-{number:04d}")
    mac.add_custom_category("Caf\u00e9")
    mac.add_custom_category("CAF\u00c9")
    mac.save_budget_change(BudgetChange(None, DECEMBER, Decimal("999999999.99")))
    mac.save_budget_change(BudgetChange("Food", DECEMBER, Decimal("400.00")))
    mac.save_budget_change(BudgetChange("Food", Month(2027, 1), None))
    mac.save_setting("currency_symbol", "\u20ac")
    return mac


@pytest.fixture
def mac(tmp_path: Path) -> SqliteExpenseRepository:
    return awkward_mac(tmp_path)


@pytest.fixture
def file(mac: SqliteExpenseRepository, tmp_path: Path) -> bytes:
    """What the Mac edition's own page gives."""
    return build_app(tmp_path / "mac.db").test_client().get(EVERYTHING).data


@pytest.fixture
def sam(people: dict[str, FlaskClient]) -> Iterator[FlaskClient]:
    """Sam's browser, with an account without expenses."""
    empty(people["sam"])
    yield people["sam"]


def token(browser: FlaskClient) -> str:
    return str(get(browser, "/api/csrf-token").get_json()["csrf_token"])


def empty(browser: FlaskClient) -> None:
    for item in get(browser, "/api/expenses").get_json()["expenses"]:
        browser.delete(
            f"/api/expenses/{item['id']}",
            headers={"X-CSRFToken": token(browser)},
            base_url=BASE,
        )


def preview(browser: FlaskClient, content: bytes) -> TestResponse:
    upload = (io.BytesIO(content), "pennytrack-everything.json")
    return send(browser, f"{EVERYTHING}/preview", file=upload)


def code_in(page: TestResponse) -> str:
    found = re.search(r'name="draft" value="([^"]+)"', page.text)
    assert found is not None
    return found[1]


def confirm(browser: FlaskClient, code: str) -> TestResponse:
    return send(browser, f"{EVERYTHING}/import", draft=code)


def words(page: TestResponse) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", page.text)).split())


def content_of(browser: FlaskClient) -> dict:
    """Return a member's own complete export."""
    return json.loads(get(browser, EVERYTHING).data)


# From the Mac app


def test_everything_arrives_exactly(
    sam: FlaskClient, file: bytes, mac: SqliteExpenseRepository
) -> None:
    page = preview(sam, file)
    assert page.status_code == 200
    shown = words(page)
    assert "Preview of pennytrack-everything.json" in shown
    assert "Nothing has been imported yet." in shown
    assert "56 expenses" in shown and "3 budget changes" in shown
    assert "1 custom category" in shown and "CAF\u00c9" in shown
    assert "symbol changes from $ to \u20ac" in shown
    assert content_of(sam)["summary"]["expenses"] == 0

    reply = confirm(sam, code_in(page))
    assert (reply.status_code, reply.headers["Location"]) == (302, "/expenses")
    total = sum(expense.amount for expense in mac.list_all())
    message = f"Everything was imported: 56 expenses, \u20ac{total:,.2f} in total."
    assert message in words(get(sam, "/expenses"))

    before, after = json.loads(file), content_of(sam)
    for part in ("expenses", "budget_changes"):
        assert after[part] == before[part]
    assert after["summary"] == {**before["summary"], "custom_categories": 1}
    assert after["summary"]["total"] == str(total)
    assert after["custom_categories"] == ["Caf\u00e9"]
    assert after["settings"]["currency_symbol"] == "\u20ac"
    # The next expense goes on from the highest number.
    send(
        sam,
        "/expenses/new",
        date="2026-12-01",
        amount="1.00",
        category="Food",
        description="Next",
    )
    assert content_of(sam)["expenses"][-1]["id"] == "EXP-0061"


def test_a_member_s_own_export_can_be_loaded_again(
    sam: FlaskClient, file: bytes
) -> None:
    confirm(sam, code_in(preview(sam, file)))
    own = get(sam, EVERYTHING).data
    zone = json.loads(own)["settings"]["time_zone"]
    for _ in range(3):
        empty(sam)
    assert content_of(sam)["summary"]["expenses"] == 0
    assert confirm(sam, code_in(preview(sam, own))).status_code == 302
    after = content_of(sam)
    assert after["expenses"] == json.loads(own)["expenses"]
    assert after["settings"]["time_zone"] == zone


def test_what_the_account_has_is_kept_or_replaced(
    sam: FlaskClient, file: bytes
) -> None:
    send(sam, "/budgets/set", budget="category:Food", month="2026-12", amount="1.00")
    send(sam, "/budgets/set", budget="category:Food", month="2026-11", amount="2.00")
    send(sam, "/categories", name="caf\u00e9")
    send(sam, "/categories", name="Hobby")
    page = preview(sam, file)
    shown = words(page)
    assert "1 budget change of yours is replaced." in shown
    assert "1 other budget change of yours stays." in shown
    assert "You have 1 category of these already." in shown
    confirm(sam, code_in(page))
    after = content_of(sam)
    assert after["custom_categories"] == ["caf\u00e9", "Hobby"]
    budgets = {(b["category"], b["from"]): b["amount"] for b in after["budget_changes"]}
    assert budgets == {
        ("Food", "2026-11"): "2.00",
        (None, "2026-12"): "999999999.99",
        ("Food", "2026-12"): "400.00",
        ("Food", "2027-01"): None,
    }


# Refused, and nothing changes


def test_an_account_with_expenses_is_refused(
    people: dict[str, FlaskClient], file: bytes
) -> None:
    sam = people["sam"]
    before = content_of(sam)["expenses"]
    page = preview(sam, file)
    assert page.status_code == 409
    assert "Yours has 1 expense. Nothing was imported." in words(page)
    assert 'href="#everything-file"' in page.text
    assert "<title>Error: " in page.text
    empty(sam)
    code = code_in(preview(sam, file))
    # An expense that comes after the preview.
    send(sam, "/expenses/new", **{key: before[0][key] for key in before[0]} | {})
    late = confirm(sam, code)
    assert late.status_code == 409
    assert "Yours has 1 expense" in words(late)
    assert content_of(sam)["summary"]["expenses"] == 1
    # The preview was not used up.
    empty(sam)
    assert confirm(sam, code).status_code == 302


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"date,amount\n", "This is not a file that"),
        (b"\xff", "This is not a file that"),
        (None, "Choose a file"),
    ],
)
def test_another_file_changes_nothing(
    sam: FlaskClient, content: bytes | None, expected: str
) -> None:
    page = (
        send(sam, f"{EVERYTHING}/preview") if content is None else preview(sam, content)
    )
    assert page.status_code == 400
    assert expected in words(page)
    assert "Confirm the import" not in page.text


def test_problems_are_listed_and_escaped(sam: FlaskClient, file: bytes) -> None:
    document = json.loads(file)
    document["expenses"][0]["description"] = "<b>" * 100
    page = preview(sam, json.dumps(document).encode())
    assert page.status_code == 400
    assert "EXP-0003: the description has 300 characters." in words(page)
    assert "<b><b>" not in page.text


def test_a_name_with_markup_is_escaped(sam: FlaskClient, file: bytes) -> None:
    document = json.loads(file)
    document["custom_categories"] = ["<I>x</I>", "<i>X</i>"]
    page = preview(sam, json.dumps(document).encode())
    assert page.status_code == 200
    assert "<i>X</i>" not in page.text and "&lt;i&gt;X&lt;/i&gt;" in page.text


def test_together_there_may_not_be_too_many(
    sam: FlaskClient, file: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    send(sam, "/budgets/set", budget="category:Food", month="2020-01", amount="1.00")
    monkeypatch.setattr(everything_pages, "MAX_BUDGET_CHANGES", 3)
    page = preview(sam, file)
    assert page.status_code == 400
    assert "there would be more than 3." in words(page)
    monkeypatch.undo()
    send(sam, "/categories", name="Hobby")
    monkeypatch.setattr(everything_pages, "MAX_CUSTOM_CATEGORIES", 1)
    assert "there would be more than 1." in words(preview(sam, file))


def test_a_change_after_the_preview_shows_a_new_one(
    sam: FlaskClient, file: bytes
) -> None:
    code = code_in(preview(sam, file))
    send(sam, "/budgets/set", budget="category:Food", month="2026-12", amount="1.00")
    changed = confirm(sam, code)
    assert changed.status_code == 409
    assert "Your account changed after the preview" in words(changed)
    assert content_of(sam)["summary"]["expenses"] == 0
    assert confirm(sam, code).status_code == 400
    assert confirm(sam, code_in(changed)).status_code == 302


def test_a_difference_afterwards_undoes_everything(
    sam: FlaskClient, file: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Break the saving in each part. The website must notice, and keep nothing."""
    before = content_of(sam)
    code = code_in(preview(sam, file))
    storage = "pennytrack_hosted.postgres_storage"
    broken = (
        ("to_cents", lambda amount: int(amount * 100) + 1),
        ("_SAVE_BUDGETS", "SELECT %s, %s::text[], %s::date[], %s::bigint[]"),
        ("_ADD_CATEGORIES", "SELECT %s, %s::text[]"),
    )
    for name, wrong in broken:
        with monkeypatch.context() as patch:
            patch.setattr(f"{storage}.{name}", wrong)
            assert confirm(sam, code).status_code == 503, name
        assert content_of(sam)["expenses"] == before["expenses"] == []
        assert content_of(sam)["settings"] == before["settings"]
    insert = PostgresStorage._insert_as

    def loses_one(self: PostgresStorage, numbers: list, drafts: tuple) -> object:
        return insert(self, numbers[1:], drafts[1:])

    def mixes_them_up(self: PostgresStorage, numbers: list, drafts: tuple) -> object:
        """The total is still right."""
        return insert(self, numbers, drafts[::-1])

    for wrong in (loses_one, mixes_them_up):
        with monkeypatch.context() as patch:
            patch.setattr(PostgresStorage, "_insert_as", wrong)
            assert confirm(sam, code).status_code == 503
    assert content_of(sam)["expenses"] == []
    assert confirm(sam, code).status_code == 302


# The preview


def test_each_kind_of_file_has_its_own_button(sam: FlaskClient, file: bytes) -> None:
    code = code_in(preview(sam, file))
    assert send(sam, "/import-export/import", draft=code).status_code == 400
    csv = b"date,amount,category,description\n2026-12-02,3.50,Food,Snack\n"
    page = send(sam, "/import-export/preview", file=(io.BytesIO(csv), "a.csv"))
    csv_code = code_in(page)
    # Only the newest preview is kept, whatever kind it is.
    assert confirm(sam, code).status_code == 400
    assert confirm(sam, csv_code).status_code == 400
    assert send(sam, "/import-export/import", draft=csv_code).status_code == 302


def test_a_preview_lasts_an_hour(
    sam: FlaskClient, file: bytes, operator: psycopg.Connection
) -> None:
    code = code_in(preview(sam, file))
    pass_time(operator, "1 hour")
    assert confirm(sam, code).status_code == 400
    assert content_of(sam)["expenses"] == []


def test_a_double_click_imports_once(
    site: Flask, sam: FlaskClient, file: bytes
) -> None:
    code, secret = code_in(preview(sam, file)), token(sam)
    copies = [copy_to(site, sam) for _ in range(4)]
    start = threading.Barrier(4)

    def press(copy: FlaskClient) -> int:
        form = {"csrf_token": secret, "draft": code}
        start.wait(20)
        return copy.post(f"{EVERYTHING}/import", data=form, base_url=BASE).status_code

    with ThreadPoolExecutor(4) as crowd:
        assert sorted(crowd.map(press, copies)) == [302, 400, 400, 400]
    assert content_of(sam)["summary"]["expenses"] == 56


def test_an_expense_cannot_slip_in_while_it_is_imported(
    site: Flask,
    sam: FlaskClient,
    file: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, secret, tab = code_in(preview(sam, file)), token(sam), copy_to(site, sam)
    snack = {"date": "2026-12-02", "amount": "3.50", "category": "Food"}
    snack["description"] = "Slipped in"
    adding = []
    real = everything_pages.read_everything
    with ThreadPoolExecutor(1) as other:

        def slow(text: str) -> object:
            headers = {"X-CSRFToken": secret}
            path = "/api/expenses"
            adding.append(
                other.submit(tab.post, path, json=snack, headers=headers, base_url=BASE)
            )
            with pytest.raises(TimeoutError):
                adding[0].result(0.5)
            return real(text)

        monkeypatch.setattr(everything_pages, "read_everything", slow)
        assert confirm(sam, code).status_code == 302
        assert adding[0].result(20).get_json()["id"] == "EXP-0061"


def test_the_website_promises_no_copy_of_a_database(sam: FlaskClient) -> None:
    csv = b"date,amount,category,description\n2026-12-02,3.50,Food,Snack\n"
    page = send(sam, "/import-export/preview", file=(io.BytesIO(csv), "a.csv"))
    assert "Either every row is imported or none is." in page.text
    assert "copies your database" not in page.text


def test_a_full_account_fits(sam: FlaskClient, tmp_path: Path) -> None:
    big = tmp_path / "big"
    big.mkdir()
    storage = SqliteExpenseRepository(big / "mac.db")
    day = datetime.date(2020, 1, 1)
    storage.add_many(
        NewExpense(
            day + datetime.timedelta(n % 2000), Decimal("0.29"), "Food", "x" * 200
        )
        for n in range(10_000)
    )
    content = build_app(big / "mac.db").test_client().get(EVERYTHING).data
    assert confirm(sam, code_in(preview(sam, content))).status_code == 302
    found = content_of(sam)["summary"]
    assert (found["expenses"], found["total"]) == (10_000, "2900.00")
