"""What one account may keep and do, on the whole website and Postgres (FR-58)."""

import datetime
import io
import json
import re
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import psycopg
import pytest
from flask import Flask, g
from flask.testing import FlaskClient
from helpers import build_app
from test_import_everything import content_of, empty, preview, token
from test_made_up_data import after, api, words
from test_member_pages_database import operator, people, send, site
from test_postgres_drafts import code_in, copy_to
from test_sign_in import BASE, get
from werkzeug.test import TestResponse

from pennytrack.budgets import BudgetChange, Month
from pennytrack.models import NewExpense
from pennytrack.validation import ValidationError
from pennytrack_hosted import limits
from pennytrack_hosted.daily_limits import DailyUses
from pennytrack_hosted.limits import EXPORT, FILE, MOST_USES
from pennytrack_hosted.postgres_storage import PostgresStorage
from pennytrack_hosted.request_database import use_account

__all__ = ["operator", "people", "site"]

EXPENSE = {"date": "2026-12-10", "amount": "1.00", "category": "Food"}
HEADER = "date,amount,category,description\n"
REFUSED = psycopg.errors.CheckViolation


@pytest.fixture
def sam(people: dict[str, FlaskClient]) -> FlaskClient:
    """Sam has one expense."""
    return people["sam"]


def account_of(operator: psycopg.Connection, name: str) -> uuid.UUID:
    row = operator.execute(
        "SELECT account_id FROM pennytrack.google_identities WHERE email = %s",
        [f"{name}@example.com"],
    ).fetchone()
    assert row is not None
    return row[0]


def csv_of(*rows: str) -> bytes:
    return (HEADER + "".join(f"2026-12-02,3.50,{row}\n" for row in rows)).encode()


def upload(browser: FlaskClient, path: str, content: bytes) -> TestResponse:
    return browser.post(
        path,
        data={"file": (io.BytesIO(content), "a.csv"), "csrf_token": token(browser)},
        headers={"X-CSRFToken": token(browser)},
        base_url=BASE,
    )


def error_of(reply: TestResponse) -> tuple[int, str, str]:
    error = reply.get_json()["error"]
    return reply.status_code, error["title"], error["message"]


# Texts


def test_a_long_description_is_an_error_at_its_field(sam: FlaskClient) -> None:
    text = "x" * 201
    page = send(sam, "/expenses/new", **EXPENSE, description=text)
    assert page.status_code == 400
    message = "Description can have at most 200 characters, and this has 201."
    assert message in words(page)
    assert text in page.text
    path = "/expenses/EXP-0001/edit"
    stamp = re.search(r'name="stamp" value="([^"]+)"', get(sam, path).text)
    assert stamp is not None
    page = send(sam, path, **EXPENSE, description=text, stamp=stamp[1])
    assert page.status_code == 400 and message in words(page)
    assert len(content_of(sam)["expenses"]) == 1
    # Spaces around it do not count.
    fits = send(sam, "/expenses/new", **EXPENSE, description=f"  {'x' * 200}  ")
    assert fits.status_code == 302


def test_long_texts_are_refused_everywhere(sam: FlaskClient) -> None:
    long = "Category can have at most 50 characters, and this has 51."
    page = send(sam, "/categories", name="c" * 51)
    assert page.status_code == 400 and long in words(page)
    tries: tuple[tuple[str, str, dict], ...] = (
        ("POST", "/api/categories", {"name": "c" * 51}),
        ("POST", "/api/budgets", {"category": "c" * 51, "amount": "1.00"}),
        (
            "POST",
            "/api/expenses",
            {**EXPENSE, "category": "c" * 51, "description": "x"},
        ),
        ("PATCH", "/api/expenses/EXP-0001", {"category": "c" * 51}),
    )
    before = content_of(sam)
    for method, path, body in tries:
        assert error_of(api(sam, method, path, **body)) == (400, "Invalid input", long)
    reply = api(sam, "PATCH", "/api/expenses/EXP-0001", description="x" * 201)
    assert error_of(reply)[2].startswith("Description can have at most 200")
    for part in ("expenses", "budget_changes", "custom_categories"):
        assert content_of(sam)[part] == before[part]
    assert api(sam, "POST", "/api/categories", name="c" * 50).status_code == 201


def test_a_csv_file_lists_each_long_row(sam: FlaskClient) -> None:
    rows = csv_of("Food,Fine", f"Food,{'x' * 201}", f"{'c' * 51},{'x' * 300}")
    page = upload(sam, "/import-export/preview", rows)
    shown = words(page)
    assert "3 Description can have at most 200 characters, and this has 201." in shown
    assert (
        "4 Category can have at most 50 characters, and this has 51. "
        "Description can have at most 200 characters, and this has 300." in shown
    )
    assert 'name="draft"' not in page.text
    plan = upload(sam, "/api/import/preview", rows).get_json()
    assert [error["row"] for error in plan["errors"]] == [3, 4]
    assert upload(sam, "/api/import", rows).status_code == 400
    assert content_of(sam)["summary"]["expenses"] == 1


@pytest.mark.parametrize(
    ("table", "column", "most"),
    [
        ("expenses", "description", 200),
        ("expenses", "category", 50),
        ("categories", "name", 50),
        ("budget_changes", "category", 50),
        ("settings", "key", 50),
        ("settings", "value", 100),
    ],
)
def test_postgres_refuses_long_texts_by_itself(
    sam: FlaskClient,
    operator: psycopg.Connection,
    table: str,
    column: str,
    most: int,
) -> None:
    """In case the code ever forgets. Every letter counts as one."""
    row = {
        "expenses": {
            "number": 50,
            "date": "2026-12-10",
            "amount_cents": 1,
            "category": "Food",
            "description": "x",
        },
        "categories": {"name": "x"},
        "budget_changes": {"category": "x", "effective_from": "2026-12-01"},
        "settings": {"key": "x", "value": "x"},
    }[table]
    account = account_of(operator, "sam")

    def insert(text: str) -> None:
        values = {"account_id": account, **row, column: text}
        names, places = ", ".join(values), ", ".join(["%s"] * len(values))
        query = f"INSERT INTO pennytrack.{table} ({names}) VALUES ({places})"
        operator.execute(query.encode(), list(values.values()))

    with pytest.raises(REFUSED):
        insert("\U0001f370" * (most + 1))
    insert("\U0001f370" * most)


# How many


def test_the_last_expense_that_fits(
    sam: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MAX_EXPENSES", 3)
    page = upload(sam, "/import-export/preview", csv_of("Food,A", "Food,B", "Food,C"))
    assert page.status_code == 409
    assert (
        "These 3 expenses do not fit. An account can have 3, and yours has room for "
        "2 more. Nothing was saved." in words(page)
    )
    reply = upload(sam, "/api/import", csv_of("Food,A", "Food,B", "Food,C"))
    assert error_of(reply)[:2] == (409, "Limit reached")
    assert content_of(sam)["summary"]["expenses"] == 1

    code = code_in(upload(sam, "/import-export/preview", csv_of("Food,A", "Food,B")))
    assert send(sam, "/import-export/import", draft=code).status_code == 302
    page = send(sam, "/expenses/new", **EXPENSE, description="One too many")
    assert page.status_code == 409
    shown = words(page)
    assert "Limit reached" in shown and "limit of 3 expenses" in shown
    assert "Delete some you no longer need, or download everything first" in shown
    reply = api(sam, "POST", "/api/expenses", **EXPENSE, description="One too many")
    assert error_of(reply)[:2] == (409, "Limit reached")
    assert content_of(sam)["summary"]["expenses"] == 3
    # Changing and deleting still work, and make room.
    assert api(sam, "PATCH", "/api/expenses/EXP-0001", amount="2.00").status_code == 200
    assert api(sam, "DELETE", "/api/expenses/EXP-0002").status_code == 200
    reply = api(sam, "POST", "/api/expenses", **EXPENSE, description="Fits again")
    assert reply.status_code == 201


def test_duplicates_count_when_they_are_imported(
    sam: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MAX_EXPENSES", 2)
    page = upload(sam, "/import-export/preview", csv_of("Food,A", "Food,A"))
    code = code_in(page)
    both = send(sam, "/import-export/import", draft=code, include_duplicates="true")
    assert both.status_code == 409
    assert send(sam, "/import-export/import", draft=code).status_code == 302
    assert content_of(sam)["summary"]["expenses"] == 2


def test_categories_and_budgets_have_an_end(
    sam: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "MAX_CUSTOM_CATEGORIES", 1)
    monkeypatch.setattr(limits, "MAX_BUDGET_CHANGES", 1)
    assert send(sam, "/categories", name="One").status_code == 302
    page = send(sam, "/categories", name="Two")
    assert page.status_code == 409
    assert "Categories cannot be deleted, so use one that you have." in words(page)
    form = {"budget": "overall", "month": "2026-12"}
    assert send(sam, "/budgets/set", **form, amount="1.00").status_code == 302
    other = {**form, "month": "2027-01"}
    page = send(sam, "/budgets/set", **other, amount="1.00")
    assert page.status_code == 409 and "budget changes" in words(page)
    assert send(sam, "/budgets/stop", **other).status_code == 409
    # The one that is there can still be changed.
    assert send(sam, "/budgets/set", **form, amount="2.00").status_code == 302
    after_all = content_of(sam)
    assert after_all["custom_categories"] == ["One"]
    assert [b["amount"] for b in after_all["budget_changes"]] == ["2.00"]


@pytest.mark.parametrize("what", ["expense", "category", "budget"])
def test_only_one_of_two_gets_the_last_place(
    hosted_database: str,
    sam: FlaskClient,
    operator: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """The second waits until the first is saved, and counts after that."""
    empty(sam)
    for name in ("MAX_EXPENSES", "MAX_CUSTOM_CATEGORIES", "MAX_BUDGET_CHANGES"):
        monkeypatch.setattr(limits, name, 1)
    account = account_of(operator, "sam")
    snack = NewExpense(datetime.date(2026, 12, 1), Decimal("1.00"), "Food", "Snack")
    works: dict[str, Callable[[PostgresStorage, int], object]] = {
        "expense": lambda storage, n: storage.add(snack),
        "category": lambda storage, n: storage.add_custom_category(f"Name {n}"),
        "budget": lambda storage, n: storage.save_budget_change(
            BudgetChange("Food", Month(2026, n), Decimal("1.00"))
        ),
    }

    def work(connection: psycopg.Connection, number: int) -> None:
        use_account(connection, account)
        storage = PostgresStorage(connection, account, for_change=True)
        works[what](storage, number)

    def second() -> None:
        with psycopg.connect(hosted_database) as connection:
            work(connection, 2)

    with ThreadPoolExecutor(1) as other:
        with psycopg.connect(hosted_database) as first:
            work(first, 1)
            waiting = other.submit(second)
            with pytest.raises(TimeoutError):
                waiting.result(0.5)
        with pytest.raises(limits.LimitReachedError):
            waiting.result(20)


def test_settings_say_how_many_there_are(sam: FlaskClient) -> None:
    assert "1 of 10,000 expenses." in words(get(sam, "/settings"))


# How often


def fill(
    operator: psycopg.Connection, kind: str, count: int, ago: str = "1 hour"
) -> None:
    """Note uses for Sam, all at one time in the past."""
    operator.execute(
        "INSERT INTO pennytrack.daily_uses (account_id, kind, used_at) "
        "SELECT %s, %s, now() - %s::interval FROM generate_series(1, %s)",
        [account_of(operator, "sam"), kind, ago, count],
    )


def uses(operator: psycopg.Connection, name: str = "sam") -> dict[str, int]:
    rows = operator.execute(
        "SELECT kind, count(*) FROM pennytrack.daily_uses WHERE account_id = %s "
        "GROUP BY kind",
        [account_of(operator, name)],
    ).fetchall()
    return dict(rows)


GOOD = csv_of("Food,A")
FILE_WAYS = {
    "/import-export/preview": 400,
    "/import-export/everything/preview": 409,
    "/api/import/preview": 400,
    "/api/import": 400,
}
EXPORT_WAYS = ("/import-export/export", "/import-export/everything", "/api/export")


def test_every_way_is_counted_also_if_the_file_is_refused(
    sam: FlaskClient, operator: psycopg.Connection
) -> None:
    for count, (path, status) in enumerate(FILE_WAYS.items(), start=1):
        assert upload(sam, path, b"nonsense\n").status_code == status, path
        assert uses(operator) == {FILE: count}, path
    for count, path in enumerate(EXPORT_WAYS, start=1):
        assert get(sam, path).status_code == 200
        assert uses(operator)[EXPORT] == count, path
    # Confirming is part of the same file, and other pages are not counted.
    code = code_in(upload(sam, "/import-export/preview", GOOD))
    send(sam, "/import-export/import", draft=code)
    for path in ("/", "/import-export", "/settings", "/reports", "/api/expenses"):
        assert get(sam, path).status_code == 200
    assert uses(operator) == {FILE: 5, EXPORT: 3}


def test_what_costs_nothing_is_not_counted(
    sam: FlaskClient, operator: psycopg.Connection
) -> None:
    send(sam, "/import-export/preview")
    upload(sam, "/import-export/preview", b"\xff\xfe")
    upload(sam, "/import-export/everything/preview", b"\xff\xfe")
    get(sam, "/import-export/export?start=2026-13-01")
    get(sam, "/api/export?start=2026-13-01")
    assert uses(operator) == {}


@pytest.mark.parametrize("path", FILE_WAYS)
def test_the_21st_file_is_refused(
    sam: FlaskClient, operator: psycopg.Connection, path: str
) -> None:
    fill(operator, FILE, MOST_USES[FILE] - 1)
    assert upload(sam, path, GOOD).status_code != 429
    reply = upload(sam, path, GOOD)
    assert reply.status_code == 429
    message = "You have checked 20 files in the last 24 hours. Nothing was imported."
    if path.startswith("/api/"):
        assert error_of(reply)[1] == "Limit reached"
        assert message in error_of(reply)[2]
        assert 0 < int(reply.headers["Retry-After"]) <= 23 * 3600 + 60
    else:
        assert message in words(reply)
    # A refused one is not noted, so waiting always helps.
    assert uses(operator) == {FILE: 20}
    assert get(sam, "/api/export").status_code == 200


@pytest.mark.parametrize("path", EXPORT_WAYS)
def test_the_11th_export_is_refused(
    sam: FlaskClient, operator: psycopg.Connection, path: str
) -> None:
    fill(operator, EXPORT, MOST_USES[EXPORT] - 1)
    assert get(sam, path).status_code == 200
    reply = get(sam, path)
    assert reply.status_code == 429
    assert "attachment" not in reply.headers.get("Content-Disposition", "")
    assert "You have downloaded 10 exports in the last 24 hours." in reply.text
    assert get(sam, "/").status_code == 200


def test_time_makes_room_and_old_notes_go(
    sam: FlaskClient, operator: psycopg.Connection, people: dict[str, FlaskClient]
) -> None:
    fill(operator, EXPORT, 9)
    fill(operator, EXPORT, 1, "23 hours 59 minutes")
    assert get(sam, "/api/export").status_code == 429
    operator.execute(
        "UPDATE pennytrack.daily_uses SET used_at = used_at - interval '2 minutes'"
    )
    assert get(sam, "/api/export").status_code == 200
    assert uses(operator) == {EXPORT: 10}
    # Somebody else's use clears away Sam's old ones.
    operator.execute(
        "UPDATE pennytrack.daily_uses SET used_at = used_at - interval '1 day'"
    )
    assert get(people["kim"], "/api/export").status_code == 200
    assert (uses(operator), uses(operator, "kim")) == ({}, {EXPORT: 1})


def test_one_member_s_uses_are_nobody_else_s(
    sam: FlaskClient, operator: psycopg.Connection, people: dict[str, FlaskClient]
) -> None:
    fill(operator, EXPORT, 10)
    assert get(sam, "/api/export").status_code == 429
    assert get(people["kim"], "/api/export").status_code == 200


def test_many_at_once_get_only_the_places_that_are_left(
    site: Flask, sam: FlaskClient, operator: psycopg.Connection
) -> None:
    fill(operator, EXPORT, 7)
    copies = [copy_to(site, sam) for _ in range(8)]
    start = threading.Barrier(8)

    def export(copy: FlaskClient) -> int:
        start.wait(20)
        return get(copy, "/api/export").status_code

    with ThreadPoolExecutor(8) as crowd:
        assert sorted(crowd.map(export, copies)) == [200] * 3 + [429] * 5


def test_the_website_cannot_cheat(
    hosted_database: str, sam: FlaskClient, operator: psycopg.Connection
) -> None:
    fill(operator, EXPORT, 1)
    account = account_of(operator, "sam")
    tries: tuple[tuple[bytes, list], ...] = (
        (b"DELETE FROM pennytrack.daily_uses", []),
        (b"UPDATE pennytrack.daily_uses SET used_at = '2020-01-01'", []),
        (
            b"INSERT INTO pennytrack.daily_uses (account_id, kind, used_at) "
            b"VALUES (%s, 'file', '2020-01-01')",
            [account],
        ),
        (b"TRUNCATE pennytrack.daily_uses", []),
    )
    for query, values in tries:
        with psycopg.connect(hosted_database) as website:
            use_account(website, account)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                website.execute(query, values)
    with psycopg.connect(hosted_database) as website:
        use_account(website, account)
        website.execute("SELECT pennytrack.forget_old_uses()")
    assert uses(operator) == {EXPORT: 1}


UTC = datetime.UTC


@pytest.mark.parametrize(
    ("zone", "again", "expected"),
    [
        ("Australia/Melbourne", (31, 4, 39, 1), "You can go on at 3:40 PM."),
        ("Australia/Melbourne", (31, 13, 5, 0), "You can go on tomorrow at 12:05 AM."),
        ("Asia/Tokyo", (31, 2, 59, 30), "You can go on at 12:00 PM."),
        (None, (31, 4, 40, 0), "You can go on at 4:40 AM UTC."),
    ],
)
def test_the_message_uses_the_member_s_clock(
    site: Flask,
    sam: FlaskClient,
    operator: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    zone: str | None,
    again: tuple[int, int, int, int],
    expected: str,
) -> None:
    site.config["NOW"] = lambda: datetime.datetime(2026, 12, 31, 1, tzinfo=UTC)
    operator.execute("DELETE FROM pennytrack.settings WHERE key = 'time_zone'")
    if zone is not None:
        operator.execute(
            "INSERT INTO pennytrack.settings VALUES (%s, 'time_zone', %s)",
            [account_of(operator, "sam"), zone],
        )
    moment = datetime.datetime(2026, 12, *again, tzinfo=UTC)
    monkeypatch.setattr(PostgresStorage, "note_use", lambda self, kind, most: moment)
    reply = get(sam, "/api/export")
    assert error_of(reply)[2].endswith(expected)


def test_a_use_is_noted_before_anything_is_read(site: Flask) -> None:
    """Otherwise each request would need two connections, and they are few."""
    note = DailyUses(None, uuid.uuid4)  # type: ignore[arg-type]
    with site.test_request_context():
        g.database_connection = "in use"
        with pytest.raises(RuntimeError, match="before the page reads"):
            note(FILE)
        g.pop("database_connection")


# The Mac app


def test_the_mac_app_has_no_limits(tmp_path: object) -> None:
    client = build_app(tmp_path / "mac.db", WTF_CSRF_ENABLED=False).test_client()  # type: ignore[operator]
    body = {**EXPENSE, "category": "c" * 500, "description": "x" * 5_000}
    assert client.post("/api/expenses", json=body).status_code == 201
    for _ in range(25):
        assert client.get("/import-export/everything").status_code == 200
        file = {"file": (io.BytesIO(csv_of("Food," + "x" * 5_000)), "a.csv")}
        reply = client.post("/api/import/preview", data=file)
        assert reply.get_json()["errors"] == []


def test_each_limit_says_what_it_is() -> None:
    with pytest.raises(ValidationError):
        limits.check_text("Category", "c" * 51)
    limits.check_expenses(9_999, 1)
    with pytest.raises(limits.LimitReachedError, match="limit of 10,000 expenses"):
        limits.check_expenses(10_000, 1)
    with pytest.raises(limits.LimitReachedError, match="room for 1 more"):
        limits.check_expenses(9_999, 2)
    limits.check_categories(100)
    limits.check_budget_changes(1_000)


def test_an_import_of_everything_keeps_to_them(sam: FlaskClient) -> None:
    empty(sam)
    file = content_of(sam)
    file["custom_categories"] = [f"Name {n}" for n in range(101)]
    file["summary"]["custom_categories"] = 101
    page = preview(sam, json.dumps(file).encode())
    assert page.status_code == 400
    assert "An account online can have 100." in words(page)
    assert "Import / Export" in after(sam, get(sam, "/import-export"))
